"""F07-019. Preserve an explicit stop through failed retries, WSS and process restarts."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success, workbench
from test_rust_accounts import rotate
from test_rust_connection_retire import stopped
from test_rust_device_switch import closed
from test_rust_online import OnlineHost


async def settled(client, base, expected):
    async def read():
        status = success(await client.get(base + "/status"))
        return status if status["state"] == expected else None

    return await eventually(read)


async def refresh(client, url, cert, host, base, operation):
    count = len(host.auth)
    async with asyncio.timeout(5):
        async with workbench(client, url, cert.parent, client.headers["X-RC-Device"]) as ws:
            await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
            while json.loads(await ws.recv())["type"] != "workbench.pong":
                pass
            for _ in range(3):
                status = success(await client.get(base + "/status"))
                check(status["operationId"] == operation and not status["connectionEpoch"], "restore blocked")
                check(status["state"] in {"offline", "failed"}, "no queued connection")
                await asyncio.sleep(0.15)
    check(not host.channels and len(host.auth) == count, "refresh did not dial")


def intent(db, target):
    return db.execute(
        """SELECT operation_id,error_code FROM connection_attempts WHERE target_id=?
           AND (verified_at IS NOT NULL OR error_code='manual_disconnect') ORDER BY rowid DESC LIMIT 1""",
        (target,),
    ).fetchone()


async def run(root, binary, dist, extended):
    port = free_port()
    url = f"https://127.0.0.1:{port}"

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with OnlineHost(root).listen() as host:
        password = secrets.token_urlsafe(24)
        with service() as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as client:
                await rotate(client, initial, password)
                ready = success(await client.post(ENROLL, json=host.enrollment(True)))
                target = ready["targetId"]
                base = "targets/" + target
                if extended:
                    policy = {
                        "policy": "enabled",
                        "expectedRevision": ready["recoveryRevision"],
                        "connectionEpoch": ready["connectionEpoch"],
                    }
                    check(
                        success(await client.post(base + "/recovery", json=policy))["recoveryPolicy"]
                        == "enabled",
                        "enabled",
                    )
                manual = await stopped(client, base, ready["connectionEpoch"])
                await closed(host)
                stop = manual["operationId"]
                check(intent(db, target) == (stop, "manual_disconnect"), "stop recorded")
                if extended:
                    state = db.execute(
                        "SELECT operation_id,generation,next_at FROM target_recovery WHERE target_id=?",
                        (target,),
                    ).fetchone()
                    check(state == (None, None, None), "extended plan cancelled")
                await refresh(client, url, cert, host, base, stop)
            with db:
                db.execute(
                    "UPDATE connection_attempts SET created_at=created_at-90000 WHERE target_id=?", (target,)
                )
            async with login(url, cert.parent, password) as client:
                await refresh(client, url, cert, host, base, stop)
                check(len(host.auth) == 1, "only the enrollment has dialed")
                wrong = host.enrollment(False)["credential"] | {"password": secrets.token_urlsafe(24)}
                response = await client.post(base + "/connect", json=wrong)
                check(response.status_code == 202, "explicit attempt")
                failed = await settled(client, base, "failed")
                check(
                    failed["operationId"] == wrong["operationId"]
                    and failed["errorCode"] == "ssh_authentication",
                    "failed attempt visible",
                )
                await closed(host)
                check(intent(db, target) == (stop, "manual_disconnect"), "stop survives pruning")
                await refresh(client, url, cert, host, base, wrong["operationId"])

        with service() as (_, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, password) as client:
                await refresh(client, url, cert, host, base, wrong["operationId"])
                check(len(host.auth) == 2, "new process honors stop")
                metadata = success(await client.get(base + "/credentials"))
                request = {
                    "operationId": str(uuid4()),
                    "method": "saved_password",
                    "revision": metadata["savedPassword"]["revision"],
                }
                response = await client.post(base + "/connect", json=request)
                check(response.status_code == 202, "explicit saved attempt")
                restored = await settled(client, base, "online")
                check(
                    restored["operationId"] == request["operationId"]
                    and restored["connectionEpoch"] != ready["connectionEpoch"],
                    "new epoch",
                )
                check(intent(db, target) == (request["operationId"], None), "verified attempt clears stop")
                check(len(host.auth) == 3, "single saved dial")
        await closed(host)
        if not extended:
            with service() as (_, cert, _):
                async with login(url, cert.parent, password) as client:
                    automatic = await settled(client, base, "online")
                    check(
                        automatic["operationId"] != request["operationId"] and len(host.auth) == 4,
                        "login permitted after explicit verification",
                    )
        check(
            not host.calls("thread/resume") and not host.responses and not host.unexpected, "native activity"
        )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "extended" if extended else "default",
        "manual stop, WSS, failed SSH, restart and explicit success",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        for extended in (False, True):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), extended))
    finish()
