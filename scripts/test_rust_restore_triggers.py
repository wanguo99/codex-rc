"""F07-020/021/026. Authenticate saved, verified owner targets on login or a bound workspace WSS."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from websockets.exceptions import InvalidStatus

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success, workbench
from test_rust_accounts import USERS, rotate
from test_rust_credential_setup import Host, attempts
from test_rust_lifecycle import wait_disconnected
from test_rust_manual_stop import settled


async def ping(ws):
    await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
    async with asyncio.timeout(6):
        while json.loads(await ws.recv())["type"] != "workbench.pong":
            pass


async def reads(client, base):
    for route in ("auth/session", "targets", base + "/status", base + "/credentials", "threads"):
        success(await client.get(route))


async def workspace(client, url, cert, base, host):
    await reads(client, base)
    try:
        async with workbench(client, url, cert.parent, str(uuid4())):
            check(False, "device mismatch")
    except InvalidStatus as exc:
        check(exc.response.status_code in (401, 403), "WSS authentication failed")
    await asyncio.sleep(0.4)
    check(not host.channels and not host.auth, "no GET or rejected WSS dial")
    device = client.headers["X-RC-Device"]
    host.release.clear()
    try:
        async with workbench(client, url, cert.parent, device) as first:
            await ping(first)
            await asyncio.wait_for(host.waiting.wait(), 6)
            async with workbench(client, url, cert.parent, device) as second:
                await ping(second)
                check(len(host.auth) == 1, "no duplicate verification")
                host.release.set()
                live = await settled(client, base, "online")
    finally:
        host.release.set()
    async with workbench(client, url, cert.parent, device) as third:
        await ping(third)
        await reads(client, base)
        check(
            (await settled(client, base, "online"))["connectionEpoch"] == live["connectionEpoch"],
            "preserve healthy epoch",
        )
    return live


async def enroll(owner, host, remember=True):
    link = success(await owner.post(ENROLL, json=host.enrollment(remember)))
    if not remember:
        success(
            await owner.post("targets/" + link["targetId"] + "/credentials", json={"method": "dedicated"})
        )
    return link


async def run(root, binary, dist, case):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Host(root / str(i)).listen()) for i in range(3)]
        for host in hosts:
            host.loaded.clear()
        pins = root / "known_hosts"
        pins.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pins.chmod(0o600)
        saved, other, unverified = hosts
        password, bootstrap, peer = (secrets.token_urlsafe(24) for _ in range(3))
        with service() as (initial, cert, path):
            client = await stack.enter_async_context(login(url, cert.parent, initial))
            await rotate(client, initial, password)
            success(await client.post(USERS, json={"username": "operator", "password": bootstrap}))
            async with login(url, cert.parent, bootstrap, "operator") as owner:
                await rotate(owner, bootstrap, peer)
                await enroll(owner, other)
            link = await enroll(client, saved)
            base = "targets/" + link["targetId"]
            second = await enroll(client, unverified, case == "parallel")
        for host in hosts:
            await wait_disconnected(host)
            host.auth.clear()
        if case == "required":
            with closing(sqlite3.connect(path, isolation_level=None)) as db:
                db.execute("UPDATE users SET must_change_password=1 WHERE username='admin'")
        if case == "failure":
            saved.password = secrets.token_urlsafe(24)
            with closing(sqlite3.connect(path)) as db:
                previous = attempts(db, link["targetId"])[link["operationId"]]
        if case == "parallel":
            saved.release.clear()
        with service() as (_, cert, _):
            if case == "workspace":
                live = await workspace(client, url, cert, base, saved)
            else:
                async with login(url, cert.parent, password) as actor:
                    if case == "required":
                        check(
                            success(await actor.get("auth/session"))["mustChangePassword"],
                            "pending initialization",
                        )
                        await asyncio.sleep(0.5)
                        check(not saved.auth, "no premature restore")
                        await rotate(actor, password, secrets.token_urlsafe(24))
                    if case == "parallel":
                        try:
                            await asyncio.wait_for(saved.waiting.wait(), 6)
                            await settled(actor, "targets/" + second["targetId"], "online")
                            check(
                                len(unverified.auth) == 1 and not saved.release.is_set(),
                                "independent verification",
                            )
                        finally:
                            saved.release.set()
                    if case == "failure":

                        async def failed():
                            view = success(await actor.get(base + "/status"))
                            return view if view["state"] == "failed" else None

                        first = await eventually(failed, seconds=8)
                        await asyncio.sleep(3.4)
                        check(
                            (await failed())["operationId"] == first["operationId"],
                            "no retry plan for first failure",
                        )
                        with closing(sqlite3.connect(path)) as db:
                            records = attempts(db, link["targetId"])
                        check(
                            len(records) == 2 and records[link["operationId"]] == previous,
                            "first failure preserves the successful operation",
                        )
                        check(
                            records[first["operationId"]] == (None, "ssh_authentication"),
                            "only the new login failed",
                        )
                        live = None
                    else:
                        live = await settled(actor, base, "online")
            if live:
                check(
                    live["operationId"] != link["operationId"]
                    and live["connectionEpoch"] != link["connectionEpoch"],
                    "fresh proof",
                )
            check(
                len(saved.auth) == 1 and saved.auth[0][1] == "password", "exactly one eligible authentication"
            )
            check(
                not other.auth and (case == "parallel" or not unverified.auth),
                "foreign and unverified skipped",
            )
            for host in hosts:
                check(
                    not host.calls("thread/resume") and not host.calls("turn/start") and not host.responses,
                    "idle directory",
                )
    print("PASS", "Rust" if binary else "Python", case, "scoped restoration", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--case", choices=("login", "workspace", "required", "failure", "parallel"))
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in (args.case,) if args.case else ("login", "workspace", "required", "failure", "parallel"):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
