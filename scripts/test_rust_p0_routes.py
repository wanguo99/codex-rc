"""P0 coverage boundaries for H031, H054 and H070 on one synthetic local target."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
from uuid import uuid4

from codex_rc.server.controls import BatchBody
from codex_rc.server.operation_journal import OperationJournal
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, success
from test_rust_accounts import rotate
from test_rust_intent import IntentHost
from test_rust_roles import create, password


def batch_fixture(db, target, original, key):
    # A skipped member has no native operation. Do not create an archive request.
    batch, item = str(uuid4()), str(uuid4())
    workspace, user, epoch = db.execute(
        "SELECT workspace_id,user_id,origin_epoch FROM central_operations WHERE target_id=? AND operation_id=?",
        (target, original),
    ).fetchone()
    owner = SimpleNamespace(workspace_id=workspace, user_id=user)
    body = BatchBody.model_validate(
        dict(
            batchId=batch,
            connectionEpoch=epoch,
            confirmed=True,
            action="archive",
            items=[dict(threadId=SAVED, operationId=item)],
        )
    )
    journal = SimpleNamespace(key=key)
    manifest = OperationJournal.fingerprint(journal, owner, target, "", "batch", body)
    member = OperationJournal.fingerprint(
        journal, owner, target, SAVED, body.action, body.operation(body.items[0])
    )
    with db:
        assert (
            db.execute(
                """INSERT INTO central_batches
            (target_id,batch_id,workspace_id,user_id,actor_device,account_scope,origin_epoch,executor_id,
            action,fingerprint,item_count,created_at)
            SELECT target_id,?,workspace_id,user_id,actor_device,account_scope,origin_epoch,?,
            'archive',?,1,created_at FROM central_operations WHERE target_id=? AND operation_id=?""",
                (batch, str(uuid4()), manifest, target, original),
            ).rowcount
            == 1
        )
        db.execute(
            """INSERT INTO central_batch_members
            (target_id,batch_id,position,thread_id,operation_id,fingerprint,decision,updated_at)
            SELECT target_id,batch_id,0,?,?,?,'skipped',created_at FROM central_batches
            WHERE target_id=? AND batch_id=?""",
            (SAVED, item, member, target, batch),
        )
    return batch, item, manifest, member


async def inspect(host, actor, outsider, db, rust, key):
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
    batch, item, manifest, member = batch_fixture(db, ident, original, key)
    path = base + "/batches/" + batch
    check((await outsider.get(path)).status_code == 404, "foreign batch")
    before = db.execute("SELECT * FROM central_operations").fetchall()
    result = await actor.get(path)
    check("x-rc-stub" not in result.headers, "batch read must be authoritative")
    view = success(result)
    check(view["targetId"] == ident and view["batchId"] == batch, "reference batch scope")
    check([(i["operationId"], i["state"]) for i in view["items"]] == [(item, "skipped")], "reference member")
    check((await actor.get(base + "/batches/" + str(uuid4()))).status_code == 404, "missing batch")
    # Reproduce the old fixture separately. Neither fingerprint belongs to
    # this manifest. Neither service may disclose members of a corrupted batch.
    with db:
        for table in ("central_batches", "central_batch_members"):
            db.execute(
                f"UPDATE {table} SET fingerprint=(SELECT fingerprint FROM central_operations WHERE operation_id=?) WHERE batch_id=?",
                (original, batch),
            )
    damaged = await actor.get(path)
    check(
        damaged.status_code == 404
        and damaged.json().get("code") == "HTTP_404"
        and "items" not in damaged.json(),
        "damaged manifest disclosed",
    )
    with db:
        for table, fingerprint in (("central_batches", manifest), ("central_batch_members", member)):
            check(
                db.execute(
                    f"UPDATE {table} SET fingerprint=? WHERE target_id=? AND batch_id=?",
                    (fingerprint, ident, batch),
                ).rowcount
                == 1,
                "restore one fixture row",
            )
    check(success(await actor.get(path)) == view, "restored manifest changed")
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
                    await inspect(
                        host,
                        member,
                        admin,
                        db,
                        binary is not None,
                        (path.parent / "session-key").read_bytes(),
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
