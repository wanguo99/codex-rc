"""An explicit RC skip removes one projected async question, never a native request."""

from __future__ import annotations

import asyncio
import hmac
import json
import sqlite3

from fastapi import HTTPException

from ..async_questions import MAX_DISMISSALS, AsyncQuestion, DismissedQuestions
from ..domain import Conflict, StaleScope
from ..rpc import RpcError
from .personal import personal_db, thread_deleted


def _key(secret, scope, thread):
    # Scope and binding include both the owner and SSH identity. Anonymous
    # sessions may only share the marker within this connection epoch.
    fields = ["thread-dismissals-v1", scope.binding, scope.account or scope.epoch, thread]
    return hmac.digest(secret, json.dumps(fields).encode(), "sha256")


def _available(path, scope, thread):
    # No account probe on targets without saved questions. An existence bit
    # alone never authorizes a read of another account's markers.
    with personal_db(path, timeout=0.1) as db:
        row = db.execute(
            """SELECT EXISTS(SELECT 1 FROM thread_dismissals WHERE target=? AND binding=?),
               EXISTS(SELECT 1 FROM thread_dismissals WHERE target=? AND binding=? AND thread=?)""",
            (scope.target, scope.binding, scope.target, scope.binding, thread),
        ).fetchone()
        return row


def _load(path, scope, thread):
    with personal_db(path, timeout=0.1) as db:
        db.execute("BEGIN")
        if thread_deleted(db, scope.target, scope.account, thread):
            return []
        rows = db.execute(
            """SELECT marker FROM thread_dismissals
               WHERE target=? AND binding=? AND thread=? AND scope=? ORDER BY rowid DESC LIMIT ?""",
            (scope.target, scope.binding, thread, scope.account, MAX_DISMISSALS),
        ).fetchall()
        return [marker for (marker,) in reversed(rows) if isinstance(marker, bytes) and len(marker) == 32]


async def restore_dismissals(store, entry, state):
    """Called once at attach, with native events still buffered. No I/O on live items."""
    memory = entry.thread_memory
    initial = store.observed_scope(entry)
    thread = state.id
    if thread in memory.deleted or thread not in entry.manager.verified or not entry.manager.allowed(thread):
        return
    if state.dismissed_questions and state.dismissed_questions.key != _key(store.key, initial, thread):
        state.restore_dismissals(None)
    if not initial.account:
        cached = memory.dismissals.get((initial.binding, thread, initial.epoch))
        if cached:
            state.restore_dismissals(cached)
            return
    if memory.has_dismissals is False:
        return
    try:
        populated, present = await asyncio.to_thread(_available, store.path, initial, thread)
        # A concurrent successful dismissal always wins over a slow empty read.
        if memory.has_dismissals is None and memory.binding == initial.binding:
            memory.has_dismissals = bool(populated)
        if not present:
            return
        async with asyncio.timeout(3):
            try:
                identity = await entry.usage.account_identity(allow_accountless=True)
            except (AttributeError, TypeError, ValueError):
                return
        scope = store.observed_scope(entry)
        if (
            not isinstance(identity, tuple)
            or not scope.account
            or scope.account != store.scope_key(entry.owner, scope.target, ":".join(identity))
            or initial.binding != scope.binding
            or initial.epoch != scope.epoch
            or (initial.account and initial != scope)
        ):
            return
        markers = await asyncio.to_thread(_load, store.path, scope, thread)
        if (
            markers
            and store._memory(scope) is memory
            and thread not in memory.deleted
            and entry.manager.require(thread) is state
        ):
            closed = DismissedQuestions(_key(store.key, scope, thread), dict.fromkeys(markers))
            state.restore_dismissals(closed)
    except (HTTPException, Conflict, KeyError, RpcError, TimeoutError, ConnectionError):
        # A missing preference store must never hide an unverified question
        # or prevent the user from attaching to their session.
        return


async def dismiss(store, entry, state, req, before_send):
    """Caller holds the thread lock and owns the authenticated operation receipt."""
    scope = store.scope(entry)
    thread = state.id
    memory = entry.thread_memory
    key = _key(store.key, scope, thread)
    if not isinstance(req, AsyncQuestion):
        raise Conflict("只能关闭异步提问。")
    marker = req.dismissal_marker(key)
    for delay in (0, 0.025, 0.05):
        if delay:
            await asyncio.sleep(delay)
        if (
            store._memory(scope) is not memory
            or thread in memory.deleted
            or entry.manager.require(thread) is not state
            or not state.lock.locked()
            or not state.facts().attached
            or state.pending_uncertain
            or state.async_pending.get(req.key) is not req
            or req.submitted
            or req.dismissal_marker(key) != marker
        ):
            raise StaleScope("问题或会话状态已变化，请刷新核对。")
        if not scope.account:
            before_send()
            break
        claimed = False
        try:
            # Do not wait on a database lock in the event loop. Once the
            # writer is acquired, claim, commit and project without yielding
            # to an incoming edit, reply or account switch.
            with personal_db(store.path, timeout=0) as db:
                db.execute("BEGIN IMMEDIATE")
                if thread_deleted(db, scope.target, scope.account, thread):
                    raise Conflict("会话已删除。")
                claimed = True
                before_send()
                params = scope.target, scope.binding, thread, scope.account
                db.execute("INSERT OR REPLACE INTO thread_dismissals VALUES (?,?,?,?,?)", (*params, marker))
                db.execute(
                    """DELETE FROM thread_dismissals WHERE rowid IN (
                        SELECT rowid FROM thread_dismissals
                        WHERE target=? AND binding=? AND thread=? AND scope=?
                        ORDER BY rowid DESC LIMIT -1 OFFSET ?)""",
                    (*params, MAX_DISMISSALS),
                )
            memory.has_dismissals = True
            break
        except HTTPException as exc:
            cause = exc.__cause__
            if (
                claimed
                or not isinstance(cause, sqlite3.Error)
                or getattr(cause, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY
            ):
                raise
    else:
        raise Conflict("个人数据正在写入，请稍后重试。")

    closed = state.dismissed_questions
    if closed is None or closed.key != key:
        closed = state.dismissed_questions = DismissedQuestions(key)
    closed.remember(marker)
    if not scope.account:
        memory.dismissals[scope.binding, thread, scope.epoch] = closed
        if len(memory.dismissals) > 128:
            memory.dismissals.pop(next(iter(memory.dismissals)))
    state.async_pending.pop(req.key)
    entry.manager.changed()
