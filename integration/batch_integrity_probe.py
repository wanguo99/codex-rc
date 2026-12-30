"""Read one synthetic skipped batch from independently restarted copies. Only for batch_integrity.py."""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

CASES = ("normal", "missing", "short", "damaged", "restored")
TABLES = ("central_operations", "central_batches", "central_batch_members")
PREFIX = "INT H054 "
FINISHED = "INT H054-END"


def snapshot(db):
    """Only compare the three operation tables. Never include a row in a public observation."""
    assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert not db.execute("PRAGMA foreign_key_check").fetchall()
    return tuple(db.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() for name in TABLES)


def prepare_copy(db, case, target, batch, original):
    """Change just the stopped, disposable copy. Keep the independent resume receipt as a control."""
    if case not in CASES:
        raise ValueError("Unknown batch condition")
    assert tuple(map(len, snapshot(db))) == (1, 1, 1)
    assert db.execute(
        "SELECT operation_id FROM central_operations WHERE target_id=? AND action='resume' AND state='confirmed'",
        (target,),
    ).fetchall() == [(original,)]
    assert db.execute(
        "SELECT decision FROM central_batch_members WHERE target_id=? AND batch_id=?", (target, batch)
    ).fetchall() == [("skipped",)]
    with db:
        if case in ("missing", "short"):
            assert (
                db.execute(
                    "DELETE FROM central_batch_members WHERE target_id=? AND batch_id=?", (target, batch)
                ).rowcount
                == 1
            )
            if case == "missing":
                assert (
                    db.execute(
                        "DELETE FROM central_batches WHERE target_id=? AND batch_id=?", (target, batch)
                    ).rowcount
                    == 1
                )
        elif case == "damaged":
            # Preserve the exact stale-data input of test_rust_p0_routes.py:99-106.
            # The skipped member has no associated operation.
            for table in TABLES[1:]:
                assert (
                    db.execute(
                        f"UPDATE {table} SET fingerprint=(SELECT fingerprint FROM central_operations "
                        "WHERE target_id=? AND operation_id=?) WHERE target_id=? AND batch_id=? "
                        "AND fingerprint<>(SELECT fingerprint FROM central_operations WHERE target_id=? AND operation_id=?)",
                        (target, original, target, batch, target, original),
                    ).rowcount
                    == 1
                )
    return snapshot(db)


def connect(state, writable=False):
    path = state / "central.sqlite3"
    assert path.is_file() and path.resolve() == path
    mode = "rw" if writable else "ro"
    return closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True))


def reserve_port():
    from rust_cli import free_port

    port = free_port()
    assert port > 1023 and port not in (7002, 8001)
    return port


async def seed(root, group, host):
    """One genuine H105 to seed the journal. No H053 and no archive command."""
    from models_probe import fresh
    from rust_fixture import ACTIVE, ENROLL, SAVED, login, success
    from test_rust_p0_routes import batch_fixture

    port = reserve_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    original = str(uuid4())
    async with fresh(group, root, port) as (initial, state):
        assert state == root / "state"
        async with login(url, state, initial) as client:
            success(
                await client.post("auth/password", json=dict(currentPassword=initial, newPassword=password))
            )
        async with login(url, state, password) as client:
            identity = success(await client.get("auth/session"))
            bound = success(await client.post(ENROLL, json=host.enrollment(remember=False)))
            target, epoch = bound["targetId"], bound["connectionEpoch"]
            assert bound["state"] == "online" and epoch
            receipt = success(
                await client.post(
                    f"targets/{target}/threads/{ACTIVE}/resume",
                    json=dict(operationId=original, connectionEpoch=epoch),
                )
            )
            assert receipt["state"] == "confirmed"
    assert len(host.calls("thread/resume")) == 1
    with connect(state, writable=True) as db:
        batch, item = batch_fixture(db, target, original, (state / "session-key").read_bytes())
        rows = snapshot(db)
        assert tuple(map(len, rows)) == (1, 1, 1)
    expected = dict(
        targetId=target,
        batchId=batch,
        action="archive",
        epoch=epoch,
        items=[dict(threadId=SAVED, operationId=item, state="skipped", reviewed=False, deleteBlock=None)],
    )
    return password, identity, original, expected, rows


async def observe(root, group, host, fixture, case):
    from rollback_probe import BINARIES, profile, service
    from rust_fixture import ACTIVE, login, success
    from test_rust_roles import online

    password, identity, original, expected, source_rows = fixture
    target, batch = expected["targetId"], expected["batchId"]
    state = root / case
    shutil.copytree(root / "backup", state)
    with connect(state, writable=True) as db:
        assert snapshot(db) == source_rows
        before = prepare_copy(db, case, target, batch, original)
        assert before[0] == source_rows[0]
    port = reserve_port()
    auth = len(host.auth)
    async with service(BINARIES[group], profile(root, case, port)):
        async with login(f"https://127.0.0.1:{port}", state, password) as client:
            current = success(await client.get("auth/session"))
            for field in ("user", "workspace"):
                assert current[field]["id"] == identity[field]["id"]
            attached = await online(client, host, target)
            epoch = attached["connectionEpoch"]
            assert epoch and epoch != expected["epoch"] and len(host.auth) > auth
            base = f"targets/{target}"
            # A missing receipt must not be explained by loss of the active account.
            control = await client.get(f"{base}/operations/{original}")
            assert control.status_code == 200 and "x-rc-stub" not in control.headers
            receipt = success(control)
            assert (
                receipt["targetId"],
                receipt["threadId"],
                receipt["operationId"],
                receipt["action"],
                receipt["state"],
            ) == (target, ACTIVE, original, "resume", "confirmed")
            with connect(state) as db:
                assert snapshot(db) == before
            result = await client.get(f"{base}/batches/{batch}")
            assert "x-rc-stub" not in result.headers
            body = result.json()
            assert type(body) is dict
            members = len(body["items"]) if "items" in body and type(body["items"]) is list else None
            status = success(await client.get(f"{base}/status"))
            assert status["state"] == "online" and status["connectionEpoch"] == epoch
            with connect(state) as db:
                assert snapshot(db) == before
    with connect(state) as db:
        assert snapshot(db) == before
    return dict(
        case=case,
        h054=result.status_code,
        h068=control.status_code,
        hasItems="items" in body,
        members=members,
        exactView=body == expected,
        rows=list(map(len, before)),
        tablesUnchanged=True,
        newEpoch=True,
        authentications=len(host.auth) - auth,
        nativeArchive=len(host.calls("thread/archive")),
        nativeResponses=len(host.responses),
    )


async def exercise(root, group):
    from rust_contract import finish
    from test_rust_intent import IntentHost
    from test_rust_python_import import untouched

    async with IntentHost(root).listen() as host:
        assert host.port > 1023 and host.port not in (7002, 8001)
        host.loaded.clear()
        host.running = False
        host.pending = None
        fixture = await seed(root, group, host)
        source, backup = root / "state", root / "backup"
        shutil.copytree(source, backup)
        with untouched(source), untouched(backup):
            for case in CASES:
                facts = await observe(root, group, host, fixture, case)
                print(PREFIX + json.dumps(dict(group=group, **facts)), flush=True)
                assert not facts["nativeArchive"] and not facts["nativeResponses"]
            assert not host.unexpected
            finish()
    print(FINISHED, flush=True)


if __name__ == "__main__":
    if not (
        __debug__
        and os.geteuid()
        and len(sys.argv) == 2
        and sys.argv[1] in tuple("ABCD")
        and Path.cwd() == Path("/lab")
        and Path.home() == Path("/r/home")
        and Path(__file__).resolve() == Path("/lab/batch_integrity_probe.py")
        and (Path("/rc") / sys.argv[1]).is_file()
    ):
        raise SystemExit("Use batch_integrity.py")
    os.umask(0o077)
    with TemporaryDirectory(dir="/r") as directory:
        asyncio.run(exercise(Path(directory), sys.argv[1]))
