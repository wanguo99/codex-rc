"""Persisted per-target thread references and deferred deletion cleanup."""

from __future__ import annotations

import asyncio
from contextlib import closing
import logging
import sqlite3
from typing import Annotated, NamedTuple

from pydantic import Field, StringConstraints, ValidationError

from .personal import personal_db
from .schemas import StrictBody

ThreadId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
SeenVersion = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}$")]
log = logging.getLogger(__name__)


class TargetPreferences(StrictBody):
    pins: list[ThreadId] = Field(default_factory=list, max_length=100)
    manualOrder: list[ThreadId] = Field(default_factory=list, max_length=2000)
    seen: dict[ThreadId, SeenVersion | None] = Field(default_factory=dict, max_length=2000)

    def refs(self):
        return set(self.pins) | set(self.manualOrder) | set(self.seen)


class CleanupScope(NamedTuple):
    target: str
    epoch: str
    workspace: str
    user: str
    account: str


def remove_thread_preferences(path, keys):
    """Run only idempotent storage work here. Each store can commit independently."""
    batches = {}
    for scope, ident in keys:
        batches.setdefault(scope, set()).add(ident)
    with personal_db(path) as personal:
        personal.executemany(
            "DELETE FROM reading WHERE target=? AND scope=? AND thread=?",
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
                data = TargetPreferences.model_validate_json(row["data"], extra="ignore") if row else None
            except ValidationError:
                # Retrying the same malformed row cannot repair it. Preserve its
                # bytes and keep independent targets and their cleanup moving.
                invalid += len(ids)
                data = None
            if data and not ids.isdisjoint(data.refs()):
                data.pins = [i for i in data.pins if i not in ids]
                data.manualOrder = [i for i in data.manualOrder if i not in ids]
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
        self.worker: asyncio.Task | None = None

    def current_scope(self, entry):
        if not entry or not entry.online or not entry.manager.synchronized:
            return None
        owner = entry.owner
        account = self.scope_key(owner, entry.target, entry.usage.observed_account_scope())
        if account:
            return CleanupScope(entry.target, entry.manager.epoch, owner.workspace_id, owner.user_id, account)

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
            return
        self.pending.add(key)
        if self.worker is None:
            self.worker = asyncio.create_task(self.run())

    async def run(self):
        try:
            while self.pending:
                keys = self.pending.copy()
                for delay in (0, 0.15, 0.5):
                    if delay:
                        self.connections.observations["threadCleanupRetries"] += 1
                        await asyncio.sleep(delay)
                    try:
                        changed, invalid = await asyncio.to_thread(
                            remove_thread_preferences, self.connections.registry.repo.path, keys
                        )
                    except Exception as exc:
                        log.warning("Thread preference cleanup failed (%s)", type(exc).__name__)
                        continue
                    if invalid:
                        self.connections.observations["threadCleanupFailed"] += invalid
                        log.warning("Skipped malformed thread preferences")
                    for scope in changed:
                        entry = self.connections.active.get(scope.target)
                        if self.current_scope(entry) == scope:
                            entry.manager.preferences_revision += 1
                            entry.manager.changed()
                    break
                else:
                    self.connections.observations["threadCleanupFailed"] += len(keys)
                self.pending.difference_update(keys)
        finally:
            self.worker = None

    async def drain(self):
        if self.worker:
            await asyncio.shield(self.worker)
