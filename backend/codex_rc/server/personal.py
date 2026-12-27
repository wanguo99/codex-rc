"""Private UI state, independently restorable from the Codex RC credential store."""

import os
import sqlite3
import stat
from contextlib import closing, contextmanager

from fastapi import HTTPException

# Only for uncommitted deletion checks, after releasing the main writer.
PREFERENCE_RETRY_DELAYS = (0.05, 0.2, None)


def personal_busy(error: HTTPException) -> bool:
    cause = error.__cause__
    return (
        isinstance(cause, sqlite3.Error) and getattr(cause, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY
    )


def _ensure_private(path):
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise PermissionError
        finally:
            os.close(fd)
    except OSError as exc:
        raise HTTPException(503, "个人数据暂时不可用。") from exc


@contextmanager
def personal_db(database, *, timeout=1):
    path = database.with_name(database.name + ".personal.sqlite3")
    # Only translate filesystem errors during setup. PermissionError from a
    # caller's authorization check must still reach the HTTP 403 handler.
    _ensure_private(path)
    try:
        with closing(sqlite3.connect(path, timeout=timeout)) as db, db:
            # Concurrent readers can be the first to open a new store. Publish
            # its entire schema in one commit, without taking a writer lock on
            # normal reads or making the caller part of the setup transaction.
            if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None:
                db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS appearance(
                workspace TEXT, user TEXT, data TEXT NOT NULL, PRIMARY KEY(workspace,user))""")
            db.execute("""CREATE TABLE IF NOT EXISTS session_menus(
                workspace TEXT NOT NULL, user TEXT NOT NULL, shortcuts TEXT NOT NULL, action_order TEXT NOT NULL,
                PRIMARY KEY(workspace,user))""")
            db.execute("""CREATE TABLE IF NOT EXISTS plan_preferences(
                workspace TEXT NOT NULL, user TEXT NOT NULL, stage_order TEXT NOT NULL,
                PRIMARY KEY(workspace,user))""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_controls(
                workspace TEXT NOT NULL, user TEXT NOT NULL, swipe_left TEXT NOT NULL, buttons TEXT NOT NULL,
                PRIMARY KEY(workspace,user))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reading(
                target TEXT, scope TEXT, thread TEXT, archived INTEGER,
                revision INTEGER NOT NULL, mark TEXT, PRIMARY KEY(target,scope,thread,archived))""")
            # Scope is the owner's verified account digest. Binding additionally
            # pins derived state to this SSH destination and configuration.
            db.execute("""CREATE TABLE IF NOT EXISTS thread_terminals(
                target TEXT, binding TEXT, thread TEXT, scope TEXT, slot INTEGER,
                instance TEXT NOT NULL, state TEXT NOT NULL, confirmed_at INTEGER NOT NULL,
                PRIMARY KEY(target,binding,thread,scope,slot))""")
            db.execute("""CREATE TABLE IF NOT EXISTS thread_plans(
                target TEXT, binding TEXT, thread TEXT, scope TEXT,
                confirmed_at INTEGER NOT NULL, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL,
                PRIMARY KEY(target,binding,thread,scope))""")
            db.execute("""CREATE TABLE IF NOT EXISTS thread_dismissals(
                target TEXT, binding TEXT, thread TEXT, scope TEXT, marker BLOB NOT NULL,
                PRIMARY KEY(target,binding,thread,scope,marker))""")
            db.execute("""CREATE TABLE IF NOT EXISTS thread_mute_owners(
                workspace TEXT, user TEXT, target TEXT, thread TEXT, scope TEXT NOT NULL,
                PRIMARY KEY(workspace,user,target,thread))""")
            db.execute("""CREATE TABLE IF NOT EXISTS thread_deletions(
                target TEXT, scope TEXT, thread TEXT, workspace TEXT NOT NULL, user TEXT NOT NULL,
                epoch TEXT NOT NULL, pending INTEGER NOT NULL, PRIMARY KEY(target,scope,thread))""")
            db.execute("""CREATE INDEX IF NOT EXISTS thread_deletions_pending
                ON thread_deletions(pending) WHERE pending=1""")
            db.commit()
            yield db
    except sqlite3.Error as exc:
        raise HTTPException(503, "个人数据暂时不可用。") from exc


def thread_deleted(db, target, scope, thread):
    return (
        db.execute(
            "SELECT 1 FROM thread_deletions WHERE target=? AND scope=? AND thread=?",
            (target, scope, thread),
        ).fetchone()
        is not None
    )
