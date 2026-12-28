"""F04-011. Use only disposable HTTPS devices and a synthetic loopback SSH host."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile

from codex_rc.server.connection_policy import active_owner, live_owner
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, login, success, workbench
from test_rust_accounts import USERS, rotate
from test_rust_online import OnlineHost


def device(client):
    return client.headers["X-RC-Device"]


def expire(db, client, seconds=0):
    with db:
        check(
            db.execute(
                "UPDATE web_sessions SET expires_at=unixepoch()+? WHERE device_id=?",
                (seconds, device(client)),
            ).rowcount
            == 1,
            "one synthetic session",
        )


def sessions(db, owner):
    return set(row[0] for row in db.execute("SELECT device_id FROM web_sessions WHERE user_id=?", (owner,)))


async def closed(host):
    async with asyncio.timeout(3):
        while host.sockets or host.channels:
            await asyncio.sleep(0.025)


async def verifying(host, client, peer, target=None):
    # Enrollment verifies the directory before creating any target. An
    # explicit reconnect can already have acknowledged the attempt (202).
    host.block = "initialize" if target else "thread/list"
    body = host.enrollment(False)
    attempt = asyncio.create_task(
        client.post(f"targets/{target}/connect", json=body["credential"])
        if target
        else client.post(ENROLL, json=body)
    )
    try:
        await host.wait(1)
        check(not success(await client.post("auth/logout"))["authenticated"], "initiator logout")
        if target:
            # Keep the native handshake stalled. Even with another valid
            # device, the pending attempt must shut down on its own.
            await closed(host)
        else:
            await host.release()
        response = await attempt
        if response.status_code == 202:
            check(target and success(response)["state"] == "connecting", "verification published")
        else:
            check(
                response.status_code == 403 and "x-rc-stub" not in response.headers,
                ("expected authorization denial", response.status_code),
            )
        await closed(host)
        if target:
            status = success(await peer.get(f"targets/{target}/status"))
            check(status["state"] in {"failed", "offline"}, "late verification")
        else:
            check(not success(await peer.get("targets"))["items"], "late enrollment")
    finally:
        host.block = None
        host.held.clear()
        attempt.cancel()
        await asyncio.gather(attempt, return_exceptions=True)


async def online(host, db, admin, original, long, recent, *, state):
    target = success(await original.post(ENROLL, json=host.enrollment(False)))
    ident, epoch = target["targetId"], target["connectionEpoch"]
    path = f"targets/{ident}"
    check(target["state"] == "online" and epoch, "original online")
    owner, workspace = db.execute(
        "SELECT user_id,workspace_id FROM approved_bindings WHERE target_id=?", (ident,)
    ).fetchone()
    # The newest login expires first. Pin the expected order to the original
    # Python policy on these isolated rows. Rust also covers it directly in
    # the SQL selector unit test, without exposing the chosen device via HTTP.
    expire(db, original, 600)
    expire(db, long, 900)
    expire(db, recent, 300)
    preferred = live_owner(db, owner, workspace, device(original))
    check(preferred and preferred.device_id == device(original), "initial owner")
    check(live_owner(db, owner, workspace).device_id == device(recent), "latest issued")
    check(sessions(db, owner) == {device(c) for c in (original, long, recent)}, "initial devices")

    async def same_connection(client):
        # Let at least one background permission check run without a request.
        await asyncio.sleep(1.25)
        status = success(await client.get(path + "/status"))
        check(status["state"] == "online" and status["connectionEpoch"] == epoch, "original epoch")
        page = success(await client.get(path + "/threads"))
        check(page["epoch"] == epoch and page["threads"], "authorized directory")
        check((await admin.get(path + "/status")).status_code == 404, "foreign account")
        check(len(host.auth) == 2, "device switch reconnected")

    success(await original.post("auth/logout"))
    check((await original.get(path + "/status")).status_code == 401, "revoked device")
    check(active_owner(db, preferred).device_id == device(recent), "fallback by issue time")
    await same_connection(recent)
    expire(db, recent)
    check((await recent.get(path + "/status")).status_code == 401, "expired device")
    check(active_owner(db, preferred).device_id == device(long), "second fallback")
    await same_connection(long)
    # Both implementations supervise scans for a subscribed workbench.
    # Keep that subscription open while the last login expires, so closing
    # the browser cannot be what releases the blocked native read.
    async with workbench(long, long.headers["Origin"], state, device(long)) as stream:
        initial = json.loads(await asyncio.wait_for(stream.recv(), 5))
        check(initial["type"] == "targets.changed", "initial workbench versions")
        host.block = "thread/loaded/list"
        (primary,) = host.sockets - host.history
        await primary.send(json.dumps({"method": "thread/started", "params": {"thread": host.meta(ACTIVE)}}))
        await host.wait(1)
        expire(db, long)
        check(active_owner(db, preferred) is None, "no valid owner")
        await closed(host)
        host.block = None
        host.held.clear()
    check((await long.get(path + "/status")).status_code == 401, "last device")
    check(success(await admin.get("auth/session"))["authenticated"], "foreign session remains")
    check(sessions(db, owner) <= {device(long), device(recent)}, "session synthesized")
    return ident


async def exercise(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with OnlineHost(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with (
            server as (initial, cert, path),
            closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db,
        ):
            db.execute("PRAGMA foreign_keys=ON")
            temporary, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                success(await admin.post(USERS, json={"username": "worker", "password": temporary}))

                def worker(secret=password):
                    return login(url, cert.parent, secret, "worker")

                async with worker(temporary) as first:
                    await rotate(first, temporary, password)
                    async with worker() as owner:
                        await verifying(host, first, owner)
                        async with worker() as long, worker() as recent:
                            target = await online(host, db, admin, owner, long, recent, state=cert.parent)
                async with worker() as verifier, worker() as peer:
                    await verifying(host, verifier, peer, target)

            check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
            check(not host.unexpected and len(host.auth) == 3, "unexpected SSH or method")
            for method in ("thread/resume", "turn/start", "turn/steer", "turn/interrupt"):
                check(not host.calls(method), f"unexpected {method}")
    print("PASS", "Rust" if binary else "Python", "F04-011 verification and online owner devices", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(exercise(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
