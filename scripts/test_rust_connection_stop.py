"""F07-042/043. Isolated owner retirement and process shutdown with mixed SSH phases."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from pathlib import Path
import secrets
import signal
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_connection_retire import reconnect, stopped
from test_rust_crash import own_child
from test_rust_device_switch import closed
from test_rust_online import OnlineHost
from test_rust_roles import create, online


async def prepare(owner, hosts):
    active, lost, busy, new, _ = hosts
    healthy = success(await owner.post(ENROLL, json=active.enrollment(False)))
    saved = success(await owner.post(ENROLL, json=lost.enrollment(True)))
    target = success(await owner.post(ENROLL, json=busy.enrollment(False)))
    base = "targets/" + target["targetId"]
    await stopped(owner, base, target["connectionEpoch"])
    await closed(busy)
    busy.block = "initialize"
    await reconnect(owner, base, busy, True)
    await busy.wait(1)
    status = success(await owner.get(base + "/status"))
    check(
        status["state"] == "connecting" and status.get("progress") == "checking", "verification in progress"
    )
    new.block = "initialize"
    return healthy, saved


async def loss(owner, host, target):
    (primary,) = host.sockets - host.history
    await primary.close()

    async def waiting():
        status = success(await owner.get("targets/" + target["targetId"] + "/status"))
        return status.get("progress") == "waiting" and status["state"] == "connecting"

    await eventually(waiting, 2)


async def captured(admin, hosts, db, url, tls):
    active, lost, busy, new, survivor = hosts
    stable = success(await admin.post(ENROLL, json=survivor.enrollment(False)))
    subject, password = await create(admin, url, tls, "worker")
    user = USERS + "/" + subject
    async with login(url, tls, password, "worker") as owner:
        original, saved = await prepare(owner, hosts)
        pending = asyncio.create_task(owner.post(ENROLL, json=new.enrollment(True), timeout=7))
        try:
            await new.wait(1)
            await loss(owner, lost, saved)
            check(not success(await admin.patch(user, json={"enabled": False}))["enabled"], "disable")
            result = await asyncio.wait_for(pending, 4)
            check(result.status_code in (401, 403, 409), ("cancelled enrollment", result.status_code))
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
        await asyncio.gather(*(closed(h) for h in hosts[:4]))
        check((await owner.get("targets")).status_code == 401, "retired web login")
        check(
            not db.execute("SELECT 1 FROM approved_bindings WHERE port=?", (new.port,)).fetchone(),
            "late enrollment",
        )
        await asyncio.sleep(3.25)
        check(len(lost.auth) == 1 and len(busy.auth) == 2 and len(new.auth) == 1, "old work resumed")
    check(success(await admin.patch(user, json={"enabled": True}))["enabled"], "reactivate")
    async with login(url, tls, password, "worker") as fresh:
        next_view = await online(fresh, active, original["targetId"])
        check(next_view["connectionEpoch"] != original["connectionEpoch"], "new grant")
        await asyncio.sleep(1.15)
        for client, view, host, count in ((fresh, next_view, active, 2), (admin, stable, survivor, 1)):
            current = success(await client.get("targets/" + view["targetId"] + "/status"))
            check(
                current["state"] == "online"
                and current["connectionEpoch"] == view["connectionEpoch"]
                and len(host.auth) == count,
                "unrelated or fresh connection closed",
            )


async def shutdown(actor, hosts, child, binary, case):
    _, lost, _, new, _ = hosts
    _, saved = await prepare(actor, hosts)
    # Python's in-process close is covered by test_commercial_runtime_recovery.
    # Also hold a synchronous enrollment during the Rust HTTPS grace period.
    pending = (
        asyncio.create_task(actor.post(ENROLL, json=new.enrollment(True), timeout=8))
        if case == "enrolling"
        else None
    )
    try:
        if pending:
            await new.wait(1)
        await loss(actor, lost, saved)
        if case == "shutdown":
            # Separate the connection-manager stop from the HTTPS listener's
            # idle-client grace period. Keep the Web session valid in the DB.
            await actor.aclose()
        before = [len(h.auth) for h in hosts]
        start = asyncio.get_running_loop().time()
        if binary:
            child.send_signal(signal.SIGTERM)
        else:
            child.stdin.close()
        if pending:
            reply = await asyncio.wait_for(pending, 3)
            check(reply.status_code in (401, 403, 409, 503), ("draining registration", reply.status_code))
        check(await asyncio.to_thread(child.wait, timeout=8) == 0, "service failed to drain")
        await asyncio.gather(*(closed(h) for h in hosts))
        after = [len(h.auth) for h in hosts]
        print(
            "child drained after",
            round(asyncio.get_running_loop().time() - start, 2),
            before,
            after,
            flush=True,
        )
        await asyncio.sleep(3.25)
        check(after == [len(h.auth) for h in hosts], "retry after exit")
        return before == after
    finally:
        if pending and not pending.done():
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


async def run(root, binary, dist, case):
    clean = True
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        hosts = []
        for name in ("first", "waiting", "checking", "enrolling", "separate"):
            host = await stack.enter_async_context(OnlineHost(root / name).listen())
            host.loaded.clear()
            hosts.append(host)
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            own_child(service, root, binary) as (child, initial, cert, path),
            closing(sqlite3.connect(path)) as db,
        ):
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                if case == "owner":
                    await captured(admin, hosts, db, url, cert.parent)
                else:
                    clean = await shutdown(admin, hosts, child, binary, case)
            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "referential integrity")
        for host in hosts:
            check(
                not host.responses and not host.unexpected and not host.calls("thread/resume"),
                "native side effect",
            )
            check(not host.calls("turn/start") and not host.calls("turn/interrupt"), "native change")
    print(
        "PASS" if clean else "DIFF",
        "Rust" if binary else "Python",
        case,
        "capture, enrollment, active, verifying and waiting",
        flush=True,
    )
    return clean


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=("owner", "shutdown", "keepalive", "enrolling"))
    args = parser.parse_args()
    clean = True
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        cases = ["owner", "shutdown"]
        if binary:
            cases += ["keepalive", "enrolling"]
        for case in [args.case] if args.case else cases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                clean &= asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
    check(clean, "retry during shutdown")
