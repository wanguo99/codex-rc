"""F23-038. Crash only a child serving a disposable database and a synthetic SSH target."""

import argparse
import asyncio
from contextlib import ExitStack, closing, contextmanager
import os
from pathlib import Path
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import rust_cli
import rust_diff_python
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, SAVED, login, success
from test_rust_accounts import rotate
from test_rust_installed import rejected
from test_rust_intent import IntentHost
from test_rust_roles import online


class Stalled(IntentHost):
    def __init__(self, root):
        super().__init__(root)
        self.running = False
        self.pending = None
        self.loaded.clear()
        self.saved = {SAVED}
        self.sent = asyncio.Event()

    async def rpc(self, ws, method, params):
        if method == "turn/start" and not self.sent.is_set():
            self.sent.set()
            await ws.wait_closed()
        return await super().rpc(ws, method, params)


@contextmanager
def own_child(service, root, binary):
    """Keep the exact Popen returned at launch. Never discover a process by PID or port."""
    started = []

    def launch(command, **kwargs):
        check(not started, "only one child expected")
        if binary:
            check(command == [str(binary), "-c", str(root / "test.toml")], "private Rust profile")
        else:
            check(command[0] == sys.executable and kwargs["cwd"].parent == root, "private reference state")
        child = subprocess.Popen(command, **kwargs)
        started.append(child)
        return child

    # Observe the isolated launcher only while it enters its context.
    module = rust_cli if binary else rust_diff_python
    proxy = SimpleNamespace(Popen=launch, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL)
    stack = ExitStack()
    with patch.object(module, "subprocess", proxy):
        initial, cert, path = stack.enter_context(service)
    (child,) = started
    try:
        check(path.parent.parent == root and child.poll() is None, "isolated child")
        yield child, initial, cert, path
    finally:
        # Both standard helpers explicitly require a clean shutdown. Only
        # suppress their exit check after this test has reaped its own kill.
        crashed = child.returncode == -signal.SIGKILL
        try:
            stack.close()
        except (RuntimeError, AssertionError) as error:
            if not crashed or str(error) not in {
                "Isolated Python service did not stop gracefully",
                "Rust CLI did not shut down gracefully",
            }:
                raise


def snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "relations")
        check(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity")
        return {
            table: [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in ("central_operations", "central_batches", "central_batch_members")
        } | {
            "events": [
                tuple(row)
                for row in db.execute(
                    "SELECT operation_id,outcome FROM audit WHERE action LIKE 'thread.%' ORDER BY seq"
                )
            ],
            "policy": tuple(db.execute("SELECT days,capacity FROM audit_stream").fetchone()),
        }


async def crash(actor, host, child, path, binary):
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    thread = f"targets/{target['targetId']}/threads/{SAVED}"
    resume = dict(connectionEpoch=target["connectionEpoch"], operationId=str(uuid4()))
    check(success(await actor.post(thread + "/resume", json=resume))["state"] == "confirmed", "resume")
    body = dict(resume, operationId=str(uuid4()), text="fixture", expectedTurnId=None)
    task = asyncio.create_task(actor.post(thread + "/messages", json=body))
    try:
        await asyncio.wait_for(host.sent.wait(), 10)
        observed = snapshot(path)["central_operations"]
        check(
            len(observed) == 2
            and observed[-1]["operation_id"] == body["operationId"]
            and observed[-1]["state"] == "submitting"
            and not task.done(),
            "registered before crash",
        )
        if binary:
            # A second process cannot perform startup recovery while this
            # executor is still active, even on a different loopback port.
            contender = path.parent.parent / "contender.toml"
            contender.write_text(f"port={rust_cli.free_port()}\nconfig_dir='state'\n")
            rejected(binary, "-c", contender, message=b"already in use")
            check(snapshot(path)["central_operations"] == observed, "active executor invalidated")
        check(child.poll() is None and not task.done(), "fixture already exited")
        child.kill()
        check(child.wait(timeout=8) == -signal.SIGKILL, "expected abrupt exit")
        (result,) = await asyncio.gather(task, return_exceptions=True)
        check(isinstance(result, httpx.TransportError), "request survived crash")
        check(snapshot(path)["central_operations"] == observed, "crash finalized operation")
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return target["targetId"], body


def seed(path, ident):
    # Synthetic members include every decision, a reviewed ambiguous operation
    # and a long-lived admitted interaction. Do not alter the real in-flight row.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        batch = str(uuid4())
        db.execute(
            """INSERT INTO central_batches
            SELECT target_id,?,workspace_id,user_id,actor_device,account_scope,origin_epoch,?,
                   'archive',fingerprint,4,created_at FROM central_operations WHERE operation_id=?""",
            (batch, str(uuid4()), ident),
        )
        decisions = ("pending", "admitted", "rejected", "skipped")
        for i, decision in enumerate(decisions):
            db.execute(
                """INSERT INTO central_batch_members
                SELECT target_id,batch_id,?,?,?,fingerprint,?,created_at FROM central_batches""",
                (i, str(uuid4()), str(uuid4()), decision),
            )
        db.execute(
            """INSERT INTO central_operations
            (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
             created_at,updated_at,account_scope,actor_device,origin_epoch,executor_id)
            SELECT b.target_id,b.workspace_id,b.user_id,m.operation_id,m.thread_id,b.action,
                   m.fingerprint,'confirmed',b.created_at,m.updated_at,b.account_scope,
                   b.actor_device,b.origin_epoch,b.executor_id
            FROM central_batch_members m JOIN central_batches b USING(target_id,batch_id)
            WHERE m.decision='admitted'"""
        )
        for state in ("awaiting_confirmation", "rejected", "unknown"):
            db.execute(
                """INSERT INTO central_operations
                (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                 created_at,updated_at,reviewed_at,account_scope,actor_device,origin_epoch,executor_id)
                SELECT target_id,workspace_id,user_id,?,?, 'interaction',fingerprint,?,
                       created_at,updated_at,CASE WHEN ?='unknown' THEN updated_at END,
                       account_scope,actor_device,origin_epoch,? FROM central_operations WHERE operation_id=?""",
                (str(uuid4()), str(uuid4()), state, state, str(uuid4()), ident),
            )


def check_only(binary, path, before):
    command = [binary] if binary else [sys.executable, "-B", "-s", "-P", "-m", "codex_rc"]
    env = dict(
        os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "backend"), CODEX_RC_AUDIT_DAYS="17"
    )
    result = subprocess.run(
        [*command, "--check", "--data-dir", path.parent],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env=env,
        timeout=15,
    )
    check(result.returncode == 0 and snapshot(path) == before, "check applied recovery or policy")
    if binary:
        for table, column in (("central_batches", "executor_id"), ("central_batch_members", "updated_at")):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(f"ALTER TABLE {table} RENAME COLUMN {column} TO missing")
            rejected(binary, "--check", "--data-dir", path.parent, message=b"Missing service dependency")
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(f"ALTER TABLE {table} RENAME COLUMN missing TO {column}")
            check(snapshot(path) == before, "preflight changed rows")


def rollback(service, binary, root, path, before):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TRIGGER fail_recovery BEFORE UPDATE OF decision ON central_batch_members
                   WHEN OLD.decision='pending' AND NEW.decision='skipped'
                   BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END""")
    if binary:
        rejected(binary, "-c", root / "test.toml", message=b"fixture rollback")
    else:
        try:
            with service():
                raise AssertionError("recovery error ignored")
        except RuntimeError as error:
            check(str(error) == "Isolated Python service failed to start", "reference startup")
    check(snapshot(path) == before, "partial recovery or audit")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER fail_recovery")


def verify(before, after):
    check(before["central_batches"] == after["central_batches"], "batch header")
    changed = []
    for table, key, stale, replacement in (
        ("central_operations", "state", {"submitting", "awaiting_confirmation"}, "unknown"),
        ("central_batch_members", "decision", {"pending"}, "skipped"),
    ):
        for old, new in zip(before[table], after[table], strict=True):
            expected = old.copy()
            if old[key] in stale:
                check(new["updated_at"] > old["updated_at"], "missing transition timestamp")
                expected.update({key: replacement, "updated_at": new["updated_at"]})
                if key == "state":
                    changed.append((old["operation_id"], replacement))
            check(new == expected, ("unexpected transition", old[key]))
    check(
        len(changed) == 2 and after["events"] == before["events"] + changed, "exactly two audit transitions"
    )


def no_replay(host):
    check(len(host.calls("turn/start")) == 1 and not host.calls("turn/steer"), "native message replay")
    check(
        not host.calls("thread/start") and not host.responses and not host.unexpected, "unexpected dispatch"
    )


async def run(root, binary, dist):
    port = rust_cli.free_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)

    def service():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with Stalled(root).listen() as host:
        with own_child(service(), root, binary) as (child, initial, cert, path):
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, password)
                target, body = await crash(actor, host, child, path, binary)
        ident = body["operationId"]
        seed(path, ident)
        before = snapshot(path)
        check_only(binary, path, before)
        rollback(service, binary, root, path, before)
        with service() as (initial, cert, path):
            check(not initial, "reissued password")
            after = snapshot(path)
            verify(before, after)
            no_replay(host)
            async with login(url, cert.parent, password) as actor:
                current = await online(actor, host, target)
                check(current["connectionEpoch"] != body["connectionEpoch"], "same epoch")
                base = f"targets/{target}"
                receipt = success(await actor.get(base + "/operations/" + ident))
                check(receipt["state"] == "unknown" and not receipt["reviewed"], "missing unknown")
                duplicate = success(await actor.post(f"{base}/threads/{SAVED}/messages", json=body))
                check(duplicate == receipt and duplicate["operationId"] == ident, "same ID receipt")
                check(snapshot(path) == after, "retry changed journal")
        with service():
            check(snapshot(path) == after, "second restart changed journal")
        no_replay(host)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "crash, rollback, recovery, same-ID retry and no replay",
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
