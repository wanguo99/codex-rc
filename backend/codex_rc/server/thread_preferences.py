"""Persisted per-target thread references and deferred deletion cleanup."""

from __future__ import annotations

import asyncio
from contextlib import closing
import logging
import sqlite3
from typing import Annotated, NamedTuple

from pydantic import Field, StringConstraints, ValidationError

from .appearance import remove_deleted_mutes
from .personal import personal_db
from .schemas import StrictBody

ThreadId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
SeenVersion = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}$")]
MAX_MANUAL_ORDER = 2000
MAX_MANUAL_RANK = 2**53 - 1
ManualRanks = dict[ThreadId, Annotated[int, Field(strict=True, ge=0, le=MAX_MANUAL_RANK)]]
log = logging.getLogger(__name__)


class TargetPreferences(StrictBody):
    pins: list[ThreadId] = Field(default_factory=list, max_length=100)
    manualOrder: list[ThreadId] = Field(default_factory=list, max_length=MAX_MANUAL_ORDER)
    seen: dict[ThreadId, SeenVersion | None] = Field(default_factory=dict, max_length=2000)

    def refs(self):
        return set(self.pins) | set(self.manualOrder) | set(self.seen)


class StoredPreferences(TargetPreferences):
    """Only the server assigns ranks. Older readers ignore this optional storage field."""

    manualRanks: ManualRanks = Field(
        default_factory=dict, max_length=MAX_MANUAL_ORDER, exclude_if=lambda ranks: not ranks
    )

    def refs(self):
        return super().refs() | self.manualRanks.keys()


class CleanupScope(NamedTuple):
    target: str
    epoch: str
    workspace: str
    user: str
    account: str

    @property
    def workspace_id(self):
        return self.workspace

    @property
    def user_id(self):
        return self.user


def _remember(path, keys):
    """Commit the intent before touching either store. No native calls on recovery."""
    with personal_db(path, timeout=0.2) as db:
        db.executemany(
            """INSERT INTO thread_deletions VALUES(?,?,?,?,?,?,1)
               ON CONFLICT(target,scope,thread) DO UPDATE SET pending=1,epoch=excluded.epoch""",
            ((s.target, s.account, ident, s.workspace, s.user, s.epoch) for s, ident in keys),
        )


def _unfinished(path, limit):
    with personal_db(path, timeout=0.2) as db:
        rows = db.execute(
            """SELECT target,epoch,workspace,user,scope,thread FROM thread_deletions
               WHERE pending=1 ORDER BY rowid LIMIT ?""",
            (limit,),
        )
        return {(CleanupScope(*row[:5]), row[5]) for row in rows}


def _finish(path, keys):
    batches = {}
    for scope, ident in keys:
        batches.setdefault(scope, set()).add(ident)
    events = []
    with personal_db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        for scope, ids in batches.items():
            changed = remove_deleted_mutes(db, path, scope, scope.target, scope.account, ids)
            if changed:
                events.append((scope, *changed))
        # Keep a content-free tombstone. A delayed terminal probe or reading
        # mark must not resurrect a permanently deleted native thread.
        db.executemany(
            "UPDATE thread_deletions SET pending=0 WHERE target=? AND scope=? AND thread=? AND epoch=?",
            ((s.target, s.account, ident, s.epoch) for s, ident in keys),
        )
    return events


def remove_thread_preferences(path, keys):
    """Run only idempotent storage work here. Each store can commit independently."""
    batches = {}
    for scope, ident in keys:
        batches.setdefault(scope, set()).add(ident)
    with personal_db(path) as personal:
        for table in ("reading", "thread_terminals", "thread_plans", "thread_dismissals"):
            personal.executemany(
                f"DELETE FROM {table} WHERE target=? AND scope=? AND thread=?",
                ((scope.target, scope.account, ident) for scope, ident in keys),
            )

    # As with the operation writer, don't hold the repository's process lock
    # while SQLite waits for a competing writer. Never create a missing store.
    uri = path.absolute().as_uri() + "?mode=rw"
    changed = set()
    invalid = 0
    with closing(sqlite3.connect(uri, uri=True, timeout=0.1)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        for scope, ids in batches.items():
            owner = (scope.target, scope.workspace, scope.user, scope.account)
            row = db.execute(
                """SELECT data FROM central_preferences
                   WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?""",
                owner,
            ).fetchone()
            try:
                data = StoredPreferences.model_validate_json(row["data"], extra="ignore") if row else None
            except ValidationError:
                # Retrying the same malformed row cannot repair it. Preserve its
                # bytes and keep independent targets and their cleanup moving.
                invalid += len(ids)
                data = None
            if data and not ids.isdisjoint(data.refs()):
                data.pins = [i for i in data.pins if i not in ids]
                data.manualOrder = [i for i in data.manualOrder if i not in ids]
                for ident in ids:
                    data.manualRanks.pop(ident, None)
                data.seen = {i: version for i, version in data.seen.items() if i not in ids}
                db.execute(
                    """UPDATE central_preferences SET revision=revision+1,data=?
                            WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?""",
                    (data.model_dump_json(), *owner),
                )
                changed.add(scope)
            if db.executemany(
                """DELETE FROM central_push_mutes
                   WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=? AND thread_id=?""",
                ((*owner, ident) for ident in ids),
            ).rowcount:
                changed.add(scope)
    return changed, invalid


class ThreadPreferenceCleanup:
    """Coalesce the RPC notification and the explicit delete result on the loop."""

    def __init__(self, connections, scope_key):
        self.connections = connections
        self.scope_key = scope_key
        self.pending: set[tuple[CleanupScope, str]] = set()
        self.deferred: set[tuple[CleanupScope, str]] = set()
        self.worker: asyncio.Task | None = None
        self.mutes_changed = lambda owner, changed, revision: None
        self.path = connections.registry.repo.path

    def current_scope(self, entry):
        if not entry or not entry.online or not entry.manager.synchronized:
            return None
        owner = entry.owner
        account = self.scope_key(owner, entry.target, entry.usage.observed_account_scope())
        if account:
            return CleanupScope(entry.target, entry.manager.epoch, owner.workspace_id, owner.user_id, account)

    def mute_owners(self, owner, settings):
        evidence = {}
        for item in settings.mutedSessions:
            entry = self.connections.active.get(item.target)
            scope = self.current_scope(entry)
            if (
                scope
                and (scope.workspace, scope.user) == (owner.workspace_id, owner.user_id)
                and entry.manager.allowed(item.threadId)
                and item.threadId in entry.manager.verified
                and item.threadId in entry.manager.states
                and not entry.rpc.closed.is_set()
            ):
                evidence[item.target, item.threadId] = scope.account
        return evidence

    async def recover(self):
        await self.flush_deferred()
        room = 1024 - len(self.pending)
        if room > 0:
            found = await asyncio.to_thread(_unfinished, self.path, room)
            self.pending.update(list(found)[: 1024 - len(self.pending)])
        if self.pending and self.worker is None:
            self.worker = asyncio.create_task(self.run())

    async def maintain(self):
        while True:
            try:
                await self.recover()
            except Exception as exc:
                log.warning("Could not inspect pending thread cleanup (%s)", type(exc).__name__)
            await asyncio.sleep(60)

    def enqueue(self, target, ident):
        # Capture the verified owner and account now. A later retry can run
        # after another account has taken the same target and thread ID.
        scope = self.current_scope(self.connections.active.get(target))
        if not scope:
            return
        key = (scope, ident)
        if key in self.pending:
            return
        if len(self.pending) >= 1024:
            self.connections.observations["threadCleanupFailed"] += 1
            log.warning("Thread preference cleanup queue full")
            if len(self.deferred) < 1024:
                self.deferred.add(key)
            return
        self.pending.add(key)
        if self.worker is None:
            self.worker = asyncio.create_task(self.run())

    async def run(self):
        try:
            while self.pending:
                keys = self.pending.copy()
                remembered = False
                for delay in (0, 0.15, 0.5):
                    if delay:
                        self.connections.observations["threadCleanupRetries"] += 1
                        await asyncio.sleep(delay)
                    try:
                        if not remembered:
                            spill = self.deferred.copy()
                            await asyncio.to_thread(_remember, self.path, keys | spill)
                            self.deferred.difference_update(spill)
                            remembered = True
                        changed, invalid = await asyncio.to_thread(remove_thread_preferences, self.path, keys)
                        muted = await asyncio.to_thread(_finish, self.path, keys)
                    except Exception as exc:
                        log.warning("Thread preference cleanup failed (%s)", type(exc).__name__)
                        continue
                    if invalid:
                        self.connections.observations["threadCleanupFailed"] += invalid
                        log.warning("Skipped malformed thread preferences")
                    for owner, sessions, revision in muted:
                        self.mutes_changed(owner, sessions, revision)
                    for scope in changed:
                        entry = self.connections.active.get(scope.target)
                        current = self.current_scope(entry)
                        if current and current._replace(epoch=scope.epoch) == scope:
                            entry.manager.preferences_revision += 1
                            entry.manager.changed()
                    break
                else:
                    self.connections.observations["threadCleanupFailed"] += len(keys)
                    if not remembered:
                        self.deferred.update(keys)
                self.pending.difference_update(keys)
        finally:
            self.worker = None

    async def drain(self):
        if self.worker:
            await asyncio.shield(self.worker)
        await self.flush_deferred()

    async def flush_deferred(self):
        if self.deferred:
            spill = self.deferred.copy()
            try:
                await asyncio.to_thread(_remember, self.path, spill)
            except Exception as exc:
                log.warning("Could not journal deferred thread cleanup (%s)", type(exc).__name__)
            else:
                self.deferred.difference_update(spill)
