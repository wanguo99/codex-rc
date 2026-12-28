"""F06-015/F07-009. Duplicate and concurrent explicit SSH operations cannot replace a healthy link."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_device_switch import closed
from test_rust_manual_stop import settled
from test_rust_online import OnlineHost


async def exercise(owner, peer, db, host):
    ready = success(await owner.post(ENROLL, json=host.enrollment(True)))
    target = ready["targetId"]
    base = "targets/" + target
    saved = success(await owner.get(base + "/credentials"))["savedPassword"]

    def count():
        return db.execute("SELECT count(*) FROM connection_attempts WHERE target_id=?", (target,)).fetchone()[
            0
        ]

    async def connect(client, body, status=202):
        result = await client.post(base + "/connect", json=body)
        check(result.status_code == status, ("connect", status, result.status_code))
        if status == 202:
            return success(result)

    def same(expected, value, label):
        for key in ("state", "operationId", "connectionEpoch", "lastVerifiedAt"):
            check(value[key] == expected[key], (label, key))

    await stopped(owner, base, ready["connectionEpoch"])
    await closed(host)
    before = count()
    request = dict(method="saved_password", revision=saved["revision"], operationId=str(uuid4()))
    unknown = dict(method="candidate", revision=2, candidateId=str(uuid4()), operationId=str(uuid4()))
    await connect(owner, unknown | {"revision": 1}, 422)
    await connect(owner, unknown, 409)
    check(count() == before and len(host.auth) == 1, "unavailable candidate not admitted")
    host.block = "initialize"
    try:
        group = await asyncio.gather(*(connect(client, request) for client in (owner, peer, owner, peer)))
        await host.wait(1)
        accepted = group[0]
        check(
            accepted["operationId"] == request["operationId"] and accepted["state"] == "connecting",
            "admission",
        )
        for value in group[1:]:
            same(accepted, value, "duplicate")
        for _ in range(3):
            same(accepted, await connect(peer, host.enrollment(False)["credential"]), "busy")
        await connect(peer, unknown, 409)
        check(count() == before + 1 and len(host.auth) == 2, "one pending attempt")
    finally:
        host.block = None
        if host.held:
            await host.release()
    live = await settled(owner, base, "online")
    check(live["connectionEpoch"] == accepted["connectionEpoch"], "one verified epoch")
    invalid = request | {"revision": str(uuid4())}
    same(live, await connect(peer, invalid), "latest operation")
    await connect(owner, invalid | {"operationId": str(uuid4())}, 409)
    await connect(owner, unknown, 409)
    await connect(owner, unknown | {"operationId": request["operationId"], "revision": 1}, 422)
    temp = host.enrollment(False)["credential"] | {"password": secrets.token_urlsafe(24)}
    same(live, await connect(owner, temp), "reused healthy link")
    other = success(await peer.post(base + "/reconnect", json={"operationId": str(uuid4())}))
    same(live, other, "card shortcut")
    check(count() == before + 1 and len(host.auth) == 2, "healthy reuse")
    check(success(await owner.get(base + "/credentials"))["savedPassword"] == saved, "no credential change")

    offline = await stopped(peer, base, live["connectionEpoch"])
    await closed(host)
    same(offline, await connect(owner, request), "completed operation")
    await connect(owner, invalid, 409)
    check(count() == before + 2 and len(host.auth) == 2, "completed operation never replayed")
    check(not host.calls("thread/resume") and not host.responses and not host.unexpected, "native effects")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with OnlineHost(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as owner:
                password = secrets.token_urlsafe(24)
                await rotate(owner, initial, password)
                async with login(url, cert.parent, password) as peer:
                    await exercise(owner, peer, db, host)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "same ID, concurrent validation, busy, healthy reuse, stale credentials and no replay",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
