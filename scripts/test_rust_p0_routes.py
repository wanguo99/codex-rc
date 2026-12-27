"""P0 coverage boundaries for H031, H054 and H070 on one synthetic local target."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_roles import create, password


def batch_fixture(db, target, original):
    # A skipped member has no native operation. Do not create an archive request.
    batch, item = str(uuid4()), str(uuid4())
    with db:
        assert (
            db.execute(
                """INSERT INTO central_batches
            (target_id,batch_id,workspace_id,user_id,actor_device,account_scope,origin_epoch,executor_id,
            action,fingerprint,item_count,created_at)
            SELECT target_id,?,workspace_id,user_id,actor_device,account_scope,origin_epoch,?,
            'archive',fingerprint,1,created_at FROM central_operations WHERE target_id=? AND operation_id=?""",
                (batch, str(uuid4()), target, original),
            ).rowcount
            == 1
        )
        db.execute(
            """INSERT INTO central_batch_members
            (target_id,batch_id,position,thread_id,operation_id,fingerprint,decision,updated_at)
            SELECT target_id,batch_id,0,?,?,fingerprint,'skipped',created_at FROM central_batches
            WHERE target_id=? AND batch_id=?""",
            (SAVED, item, target, batch),
        )
    return batch, item


async def inspect(host, actor, outsider, db, rust):
    windows = host.enrollment(remember=False)
    windows["windowsUser"] = windows.pop("linuxUser")
    blocked = await actor.post("enroll-windows-ssh", json=windows)
    check(blocked.status_code == 403 and not host.auth, ("cross-platform trust", blocked.status_code))
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    ident = target["targetId"]
    base = f"targets/{ident}"
    original = str(uuid4())
    body = dict(connectionEpoch=target["connectionEpoch"], operationId=original)
    check(
        success(await actor.post(base + "/threads/" + ACTIVE + "/resume", json=body))["state"] == "confirmed",
        "resume",
    )

    async def waiting():
        pending = success(await actor.get(base + "/pending"))
        check(pending["epoch"] == target["connectionEpoch"] and pending["targetId"] == ident, "snapshot")
        return [i["threadId"] for i in pending["items"] if i["pendingCount"]]

    check(await eventually(waiting) == [ACTIVE], "only the attached fixture has a pending approval")
    check((await outsider.get(base + "/pending")).status_code == 404, "foreign pending")
    batch, item = batch_fixture(db, ident, original)
    path = base + "/batches/" + batch
    check((await outsider.get(path)).status_code == 404, "foreign batch")
    before = db.execute("SELECT * FROM central_operations").fetchall()
    result = await actor.get(path)
    if rust:
        check(
            result.status_code == 422
            and result.headers.get("x-rc-stub") == "true"
            and result.json()["code"] == "NOT_IMPLEMENTED",
            "known batch placeholder",
        )
    else:
        view = success(result)
        check(view["targetId"] == ident and view["batchId"] == batch, "reference batch scope")
        check(
            [(i["operationId"], i["state"]) for i in view["items"]] == [(item, "skipped")], "reference member"
        )
    check(db.execute("SELECT * FROM central_operations").fetchall() == before, "receipt mutation")
    check(not host.calls("thread/archive") and not host.responses, "unexpected dispatch")
    print(
        "PASS",
        "Rust" if rust else "Python",
        "pin boundary, pending snapshot, batch",
        result.status_code,
        flush=True,
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with IntentHost(root).listen() as host:
        # Resume an unloaded fixture explicitly, independent of workbench auto-attachment.
        host.loaded.clear()
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as admin:
                await rotate(admin, initial, password())
                _, pw = await create(admin, url, cert.parent, "member")
                async with login(url, cert.parent, pw, "member") as member:
                    await inspect(host, member, admin, db, binary is not None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
