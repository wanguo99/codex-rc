"""F23-042. Observe the idle worker with no receipt request or live native client."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target, reserve


async def observe(target):
    db = target.db
    body = target.body()
    check(success(await target.resume(0, body))["state"] == "confirmed", "source receipt")
    success(await target.client.post(target.base + "/disconnect", json={"connectionEpoch": target.epoch}))
    calls = len(target.host.frames)
    # No API calls during the observation. Each pass stamps its operation
    # transitions together. Newer confirmations must not be swept up.
    with db:
        reserve(target, body)
        db.executemany(
            """INSERT INTO central_operations
               (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                created_at,updated_at,account_scope,origin_epoch,executor_id)
               SELECT target_id,workspace_id,user_id,?,?,'interaction',fingerprint,?,
               unixepoch()-120,unixepoch()-?,account_scope,origin_epoch,?
               FROM central_operations WHERE operation_id=?""",
            [
                (
                    str(uuid4()),
                    str(uuid4()),
                    "awaiting_confirmation" if i % 2 else "submitting",
                    0 if i == 129 else 90,
                    str(uuid4()),
                    body["operationId"],
                )
                for i in range(130)
            ],
        )
    started = monotonic()
    async with asyncio.timeout(15):
        while True:
            states = dict(db.execute("SELECT state,count(*) FROM central_operations GROUP BY state"))
            decisions = [
                row[0] for row in db.execute("SELECT decision FROM central_batch_members ORDER BY position")
            ]
            if states.get("unknown", 0) >= 129 and decisions[0] == "skipped":
                break
            await asyncio.sleep(0.05)
    check(states == {"confirmed": 2, "unknown": 129, "awaiting_confirmation": 1}, "idle worker state")
    check(decisions == ["skipped", "skipped", "rejected", "admitted"], "batch membership changed")
    sizes = sorted(
        row[0]
        for row in db.execute(
            "SELECT count(*) FROM central_operations WHERE state='unknown' GROUP BY updated_at"
        )
    )
    check(sizes == [1, 64, 64], ("pass sizes", sizes))
    check(
        len(target.host.frames) == calls and not target.host.responses, "native activity during maintenance"
    )
    print(
        "PASS idle passes 64,64,1, pending member skipped, no native activity in",
        round(monotonic() - started, 2),
        "s",
        flush=True,
    )


async def run(root, binary, dist):
    port = free_port()
    async with Host(root).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                await observe(Target(actor, host, db, link))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        print("Rust" if binary else "Python", flush=True)
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
