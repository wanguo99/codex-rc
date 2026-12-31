"""022 H054. Use only the disposable fixture in the mounted, isolated candidate namespace."""

import asyncio
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory

import integrity_022_cases as p3
from batch_integrity_probe import reserve_port
from models_probe import fresh
from rust_contract import finish
from rust_diff import check, private_environment
from rust_fixture import ENROLL, login, success


def snapshot(db):
    return [
        db.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()
        for table, order in (
            ("central_batches", "batch_id"),
            ("central_batch_members", "operation_id"),
            ("central_operations", "operation_id"),
        )
    ]


def mark(**fields):
    print("INT022", json.dumps(fields, separators=(",", ":")), flush=True)


def visible(reply):
    return any(name in reply.json() for name in ("batchId", "items", "operationId", "threadId"))


async def observe(t, peer, body, url, original):
    batch = ("central_batches", "batch_id", body["batchId"])
    first, op = [item["operationId"] for item in body["items"]]
    receipt = ("central_operations", "operation_id", op)
    device = t.client.headers["X-RC-Device"]
    reader = peer.headers["X-RC-Device"]
    check(device != reader, "independent devices")
    devices = t.db.execute("SELECT action,actor_device FROM central_operations ORDER BY action").fetchall()
    check(devices == [("archive", device), ("archive", device), ("unarchive", reader)], "actor receipts")
    check(t.db.execute("SELECT actor_device FROM central_batches").fetchall() == [(device,)], "batch actor")
    check(success(await peer.get(url)) == original, "authorized device may read")
    pristine = snapshot(t.db)
    other_actor = "actor_device=(SELECT actor_device FROM central_operations WHERE action='unarchive')"
    blank = "actor_device='  '"
    tests = (
        ("peer", [(receipt, other_actor)]),
        ("null", [(receipt, "actor_device=NULL")]),
        ("operation-blob", [(receipt, "actor_device=X'FF'")]),
        ("batch-blob", [(batch, "actor_device=X'FF'")]),
        ("awaiting", [(receipt, "state='awaiting_confirmation'")]),
        ("expired", [(receipt, "state='awaiting_confirmation',updated_at=1")]),
        ("blank", [(batch, blank), (receipt, blank), ((*receipt[:2], first), blank)]),
    )
    for name, changes in tests:
        with ExitStack() as stack:
            for selector, assignment in changes:
                stack.enter_context(p3.damaged_row(t.db, *selector, assignment))
            before = snapshot(t.db)
            check(before != pristine, "missing mutation")
            read = await peer.get(url)
            retry = await t.client.post(t.base + "/batch", json=body)
            check(all("x-rc-stub" not in x.headers for x in (read, retry)), "stub receipt")
            current = t.db.execute(
                "SELECT state FROM central_operations WHERE operation_id=?", (op,)
            ).fetchone()
            unchanged = before == snapshot(t.db)
        restored = await peer.get(url)
        mark(
            case=name,
            read=read.status_code,
            readVisible=visible(read),
            retry=retry.status_code,
            retryVisible=visible(retry),
            unverified=retry.json().get("phase") == "unverified",
            unchanged=unchanged,
            awaiting=current == ("awaiting_confirmation",),
            restored=restored.status_code == 200
            and restored.json() == original
            and snapshot(t.db) == pristine,
            archive=len(t.host.calls("thread/archive")),
            unarchive=len(t.host.calls("thread/unarchive")),
        )


async def exercise(root, group):
    port = reserve_port()
    url = f"https://127.0.0.1:{port}"
    p3.observe = observe
    async with p3.Project(root).listen() as host, fresh(group, root, port) as (initial, state):
        with closing(sqlite3.connect(state / "central.sqlite3")) as db:
            async with login(url, state, initial) as actor:
                password = secrets.token_urlsafe(24)
                await p3.rotate(actor, initial, password)
                async with login(url, state, password) as peer:
                    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                    target = p3.Target(actor, host, db, link)
                    await p3.batches(target, peer, group in "CD")
                    check(not host.unexpected and not host.responses, "unexpected dispatch")
                    mark(
                        case="complete",
                        group=group,
                        archive=len(host.calls("thread/archive")),
                        unarchive=len(host.calls("thread/unarchive")),
                        responses=len(host.responses),
                        starts=len(host.calls("turn/start")),
                        extra=group in "CD",
                    )
    finish()


if __name__ == "__main__":
    assert __debug__ and os.geteuid() and len(sys.argv) == 2 and sys.argv[1] in tuple("ABCD")
    assert Path.cwd() == Path("/lab") and Path.home() == Path("/r/home")
    assert (Path("/rc") / sys.argv[1]).is_file()
    with TemporaryDirectory(dir="/r") as tmp, private_environment(Path(tmp)):
        asyncio.run(exercise(Path(tmp), sys.argv[1]))
