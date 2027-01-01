"""F24-148/149. Exercise the Rust personal importer against disposable Python stores.

Run with a Rust libtest executable via --rust-tests, or use cargo test with
the exact ignored store::import_personal::tests::python_reference test.
The worker accepts no database paths and never opens a network connection.
"""

import argparse
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from time import time
from types import SimpleNamespace

import asyncssh

from codex_rc.async_questions import AsyncQuestion
from codex_rc.recovery import quarantine
from codex_rc.server import appearance, plan_history, question_dismissals, thread_preferences, thread_store
from codex_rc.server.config import initialize_private_directory
from codex_rc.server.personal import personal_db
from codex_rc.server.preferences import PreferenceService, ReadingMark
from codex_rc.server.registry import TargetRegistry
from codex_rc.server.repository import SCHEMA_VERSION, StateRepository
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from test_rust_backup_keys import DB, PERSONAL
from test_rust_key_status import check, isolated

TABLES = (
    "appearance",
    "session_menus",
    "plan_preferences",
    "chat_controls",
    "reading",
    "thread_terminals",
    "thread_plans",
    "thread_dismissals",
    "thread_mute_owners",
    "thread_deletions",
)
THREAD = "fixture-会议"
TEST = "store::import_personal::tests::python_reference"


def member(repo, name):
    user = repo.create_user(name, "synthetic-hash")
    digest = f"synthetic-{name}"
    repo.issue(user["id"], "synthetic-hash", digest, time() + 3600)
    return repo.identity(digest)


def populate(source):
    key = initialize_private_directory(source)
    repo = StateRepository(source / DB)
    repo.bootstrap_admin("fixture-admin", "synthetic-hash")
    with repo.db(write=True) as db:
        repo.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
    owner, other = member(repo, "fixture-a"), member(repo, "fixture-b")
    registry = TargetRegistry(repo)
    host = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
    binding = ApprovedSSHBinding("127.0.0.1", 2222, "fixture", "/fixture/approved.sock", host)
    target = registry.claim(owner, registry.approve(owner.user_id, "Fixture", binding))
    service = PreferenceService(SimpleNamespace(registry=registry), key)
    store = thread_store.ThreadStore(service)
    entry = SimpleNamespace(
        owner=owner,
        target=target,
        thread_memory=thread_store.ThreadMemory(),
        manager=SimpleNamespace(epoch="fixture-epoch"),
        usage=SimpleNamespace(observed_account_scope=lambda: "fixture-account"),
    )
    scope = store.scope(entry)
    prefs = thread_preferences.StoredPreferences(
        pins=[THREAD],
        manualOrder=["second", THREAD],
        manualRanks={THREAD: 3, "second": 2**53 - 1},
        seen={THREAD: "0123456789abcdef01234567", "second": None},
    )
    with repo.db(write=True) as db:
        service.store(db, owner, target, scope.account, 5, prefs)
    settings = appearance.PersonalSettings(
        theme="dark",
        chatWidth=83,
        statusFields=["model", "permission", "effort", "connection"],
        renderAllMessages=True,
        autoInteractionPopup=False,
        mutedSessions=[{"target": target, "threadId": THREAD}],
        sessionMenuOrder=list(reversed(appearance.DEFAULT_MENU_ORDER)),
        sessionMenuActions=["search", "pin", "plan"],
        planStageOrder="unfinished",
        chatSwipeLeft="menu",
        chatButtons=["terminal", "plan"],
        terminalPasteEnter=False,
        confirmSystemPaste=True,
    )
    view = appearance.AppearanceView(revision=9, settings=settings)
    other_view = appearance.AppearanceView(
        revision=3,
        settings=settings.model_copy(
            update={"theme": "light", "mutedSessions": [], "chatButtons": [], "sessionMenuActions": []}
        ),
    )
    mark = ReadingMark(turn="轮次", item="item", offset=-2.5, pages=3, width=900, block=-1, fraction=0.25)
    question = AsyncQuestion("q", "item", {"id": "q", "question": "fixture", "options": []})
    marker = question.dismissal_marker(question_dismissals._key(key, scope, THREAD))
    with personal_db(repo.path) as db:
        appearance._store(db, owner, view)
        appearance._store(db, other, other_view)
        db.execute(
            "INSERT INTO thread_mute_owners VALUES(?,?,?,?,?)",
            (owner.workspace_id, owner.user_id, target, THREAD, scope.account),
        )
        db.execute(
            "INSERT INTO thread_dismissals VALUES(?,?,?,?,?)",
            (target, scope.binding, THREAD, scope.account, marker),
        )
        db.executemany(
            "INSERT INTO reading VALUES(?,?,?,?,?,?)",
            [
                (target, scope.account, THREAD, 0, 5, mark.model_dump_json()),
                (target, scope.account, THREAD, 1, 2, None),
            ],
        )
    plan = {"turnId": "turn", "steps": [{"step": "private-fixture 验证 🎯", "status": "inProgress"}]}
    plan_history._save(repo.path, store.plans.cipher, scope, THREAD, (plan, 1700000000000))
    terminal = {"slot": 2, "instance": "ab" * 16, "state": "idle", "confirmedAt": 1700000000123}
    check(thread_store._save_terminal(repo.path, scope, THREAD, terminal, ...), "terminal fixture")
    cleanup = thread_preferences.CleanupScope(target, scope.epoch, scope.workspace, scope.user, scope.account)
    thread_preferences._remember(repo.path, [(cleanup, "pending"), (cleanup, "done")])
    thread_preferences._finish(repo.path, [(cleanup, "done")])
    return SimpleNamespace(
        scope=scope,
        service=service,
        views=[(owner, view), (other, other_view)],
        prefs=prefs,
        cipher=store.plans.cipher,
        plan=plan,
        terminal=terminal,
        marker=marker,
    )


def stage(source, dest):
    dest.mkdir(mode=0o700)
    shutil.copyfile(source / "session-key", dest / "session-key")
    with closing(sqlite3.connect(source / DB)) as old, closing(sqlite3.connect(dest / DB)) as new:
        old.backup(new)
        new.execute("PRAGMA journal_mode=DELETE")
        with new:
            quarantine(new, "test-only")
            new.execute("DELETE FROM web_sessions")
            new.execute("UPDATE devices SET revoked_at=1")


def rows(db):
    return {table: db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() for table in TABLES}


def fingerprint(path):
    files = {}
    for p in path.iterdir():
        meta = p.stat()
        files[p.name] = (meta.st_ino, meta.st_mode, meta.st_ctime_ns, meta.st_mtime_ns, p.read_bytes())
    return files


def verify(dest, data, expected, *, revision):
    output = dest / PERSONAL
    check(output.stat().st_mode & 0o777 == 0o600 and output.stat().st_nlink == 1, "private destination")
    with closing(sqlite3.connect(output.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        check(db.execute("PRAGMA user_version").fetchone() == (8,), "Rust personal schema")
        check(db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "invalid result")
        check(rows(db) == expected, "personal row mismatch or uncommitted change copied")
        for owner, view in data.views:
            check(appearance.read_appearance(db, dest / DB, owner) == view, "appearance or menu changed")
    with StateRepository.inspect(dest / DB) as db:
        owner = data.views[0][0]
        saved = data.service.stored(db, owner, data.scope.target, data.scope.account)
        check(saved == (revision, data.prefs), "pins, manual ranks or seen versions changed")
        check(db.execute("SELECT state FROM restore_checkpoint").fetchone()[0] == "isolated", "release")
        check(db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0, "live Web login")
    record = plan_history._load(dest / DB, data.cipher, data.scope, THREAD)
    check(record == (data.plan, 1700000000000), "encrypted plan unreadable")
    terminals = thread_store._load_terminals(dest / DB, data.scope, [THREAD])
    check(terminals == {THREAD: [data.terminal]}, "terminal instance changed")
    check(question_dismissals._load(dest / DB, data.scope, THREAD) == [data.marker], "marker lost")
    check(b"private-fixture" not in output.read_bytes(), "plan was written in clear text")


def call(root, expected):
    source, dest = root / "python", root / "staged"
    before, staged = fingerprint(source), fingerprint(dest)
    print(root.name, flush=True)
    status = input()
    check(status == expected, f"unexpected importer result, wanted {expected}")
    check(fingerprint(source) == before, "source or WAL files changed")
    after = fingerprint(dest)
    if expected != "rejected":
        check(after.pop(PERSONAL, None) is not None, "missing personal image")
    check(after == staged, "staging files changed or scratch not cleaned")


def wal_case(root):
    source, dest = root / "python", root / "staged"
    data = populate(source)
    with (
        closing(sqlite3.connect(source / PERSONAL)) as writer,
        closing(sqlite3.connect(source / DB)) as central,
    ):
        for db in (writer, central):
            check(db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",), "WAL unavailable")
            db.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("UPDATE reading SET revision=11 WHERE archived=0")
        writer.commit()
        central.execute("UPDATE central_preferences SET revision=7")
        central.commit()
        stage(source, dest)
        expected = rows(writer)
        writer.execute("UPDATE reading SET revision=999 WHERE archived=0")
        central.execute("UPDATE central_preferences SET revision=999")
        for file in (DB, PERSONAL):
            check((source / (file + "-wal")).stat().st_size > 32, "no committed WAL pages")
        call(root, "copied")
        verify(dest, data, expected, revision=7)
        call(root, "rejected")
        writer.rollback()
        central.rollback()


def cold_wal_case(root, damage):
    original, source, dest = root / "writer", root / "python", root / "staged"
    data = populate(original)
    with closing(sqlite3.connect(original / PERSONAL)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("UPDATE reading SET revision=12 WHERE archived=1")
        writer.commit()
        writer.execute("UPDATE reading SET revision=15 WHERE archived=0")
        writer.commit()
        expected = rows(writer)
        shutil.copytree(original, source)
    # No process holds a SQLite lock on this exported database. The second
    # commit must never be silently lost by recovering just the first frame.
    stage(source, dest)
    wal = source / (PERSONAL + "-wal")
    index = source / (PERSONAL + "-shm")
    raw = bytearray(wal.read_bytes())
    page = int.from_bytes(raw[8:12], "big")
    check(len(raw) == 32 + 2 * (page + 24), "expected two WAL frames")
    if damage == "checksum":
        raw[32 + page + 24 + 16] ^= 1
        wal.write_bytes(raw)
    elif damage == "truncated":
        wal.write_bytes(raw[:-1])
    elif damage == "missing_commit":
        wal.write_bytes(raw[: 32 + page + 24])
    elif damage == "index":
        index.write_bytes(bytes(index.stat().st_size))
    elif damage == "orphan":
        index.unlink()
    elif damage:
        raise AssertionError("unknown fixture")
    call(root, "rejected" if damage else "copied")
    if not damage:
        verify(dest, data, expected, revision=6)


def worker():
    os.umask(0o077)
    with isolated() as root:
        source, dest = root / "python", root / "staged"
        data = populate(source)
        stage(source, dest)
        with closing(sqlite3.connect(source / PERSONAL)) as db:
            expected = rows(db)
        call(root, "copied")
        verify(dest, data, expected, revision=6)
    with isolated() as root:
        wal_case(root)
    for damage in (None, "checksum", "truncated", "missing_commit", "index", "orphan"):
        with isolated() as root:
            cold_wal_case(root, damage)
    with isolated() as root:
        source, dest = root / "python", root / "staged"
        populate(source)
        (source / PERSONAL).unlink()
        stage(source, dest)
        call(root, "empty")
        with closing(sqlite3.connect(dest / PERSONAL)) as db:
            check(not any(rows(db).values()), "invented personal data")
    for sql in (
        "UPDATE thread_plans SET ciphertext=zeroblob(length(ciphertext))",
        "UPDATE thread_plans SET confirmed_at=confirmed_at+1",
        "UPDATE thread_terminals SET binding=lower(hex(zeroblob(32)))",
        "UPDATE thread_terminals SET slot=5",
        "UPDATE thread_dismissals SET marker=printf('%032d',1)",
        "UPDATE reading SET scope='unverified'",
        "UPDATE session_menus SET action_order='[\"pin\"]'",
        'UPDATE session_menus SET shortcuts=\'["pin","pin"]\'',
        "UPDATE thread_deletions SET user='wrong-owner'",
        "DROP TABLE plan_preferences",
    ):
        with isolated() as root:
            source, dest = root / "python", root / "staged"
            populate(source)
            stage(source, dest)
            with closing(sqlite3.connect(source / PERSONAL)) as db, db:
                db.execute(sql)
            call(root, "rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--rust-tests", type=Path)
    args = parser.parse_args()
    if args.worker:
        worker()
    else:
        binary = args.rust_tests.resolve(strict=True)
        check(not Path(os.environ["TMPDIR"]).resolve(strict=True).is_relative_to("/tmp"), "private TMPDIR")
        result = subprocess.run(
            [binary, "--ignored", "--exact", TEST, "--nocapture", "--format", "pretty"],
            check=True,
            timeout=120,
            umask=0o077,
            stdout=subprocess.PIPE,
            env={**os.environ, "RC_PERSONAL_PYTHON": sys.executable},
        )
        check(b"1 passed; 0 failed" in result.stdout, "Python reference test was not executed")
        print("PASS Python personal data, WAL integrity, ownership and offline Rust conversion")
