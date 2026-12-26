"""Small account-scoped projections, never a transcript or source of authority."""

from __future__ import annotations

import asyncio
import hmac
import json
import re
from dataclasses import dataclass, field

from ..domain import StaleScope
from .personal import personal_db, thread_deleted
from .plan_history import PlanHistory
from .question_dismissals import dismiss, restore_dismissals


@dataclass(frozen=True)
class ThreadScope:
    target: str
    epoch: str
    workspace: str
    user: str
    account: str | None
    binding: str


@dataclass
class ThreadMemory:
    """Lifetime is exactly one connection. Never promote anonymous records to disk."""

    terminals: dict = field(default_factory=dict)
    plans: dict = field(default_factory=dict)
    dismissals: dict = field(default_factory=dict)
    has_dismissals: bool | None = None
    deleted: set = field(default_factory=set)
    binding: str = ""

    def discard(self, ident):
        self.deleted.add(ident)
        for records in (self.terminals, self.plans, self.dismissals):
            for key in tuple(records):
                if key[1] == ident:
                    del records[key]


def _accept(previous, instance, state, observed_at, expected_instance):
    # Replacement requires a newer discovery. A slow status probe is only
    # authoritative for the precise instance that was probed.
    if expected_instance is not ... and expected_instance != (previous and previous["instance"]):
        return False
    if previous:
        if previous["confirmedAt"] > observed_at:
            return False
        if previous["instance"] == instance:
            if previous["state"] == "ended" and state != "ended":
                return False
        elif previous["confirmedAt"] == observed_at:
            return False
    return True


def _save_terminal(path, scope, thread, item, expected_instance):
    key = (scope.target, scope.binding, thread, scope.account, item["slot"])
    with personal_db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if thread_deleted(db, scope.target, scope.account, thread):
            return False
        row = db.execute(
            """SELECT instance,state,confirmed_at FROM thread_terminals
               WHERE target=? AND binding=? AND thread=? AND scope=? AND slot=?""",
            key,
        ).fetchone()
        previous = dict(instance=row[0], state=row[1], confirmedAt=row[2]) if row else None
        if not _accept(previous, item["instance"], item["state"], item["confirmedAt"], expected_instance):
            return False
        db.execute(
            "INSERT OR REPLACE INTO thread_terminals VALUES (?,?,?,?,?,?,?,?)",
            (*key, item["instance"], item["state"], item["confirmedAt"]),
        )
        return True


def _load_terminals(path, scope, threads, *, exists=False):
    result = {}
    with personal_db(path) as db:
        db.execute("BEGIN")
        for start in range(0, len(threads), 200):
            batch = threads[start : start + 200]
            query = " FROM thread_terminals AS t WHERE target=? AND binding=? AND thread IN ("
            query += (
                ",".join("?" for _ in batch)
                + """) AND NOT EXISTS (
                SELECT 1 FROM thread_deletions AS d
                WHERE d.target=t.target AND d.scope=t.scope AND d.thread=t.thread)"""
            )
            args = (scope.target, scope.binding, *batch)
            if exists:
                if db.execute("SELECT 1" + query + " LIMIT 1", args).fetchone():
                    return True
                continue
            rows = db.execute(
                "SELECT thread,slot,instance,state,confirmed_at" + query + " AND scope=? ORDER BY slot",
                (*args, scope.account),
            )
            for thread, slot, instance, state, confirmed_at in rows:
                result.setdefault(thread, []).append(
                    dict(slot=slot, instance=instance, state=state, confirmedAt=confirmed_at)
                )
    return False if exists else result


class ThreadStore:
    def __init__(self, service):
        self.connections = service.connections
        self.path = service.repo.path
        self.key = service.key
        self.scope_key = service.scope_key
        self.plans = PlanHistory(self)

    def scope(self, entry):
        """Callers separately authorize the current browser and native thread."""
        registry = self.connections.registry
        owner, target = entry.owner, entry.target
        with registry.repo.db() as db:
            row = registry.owned(db, owner, target)
            revision = db.execute("SELECT config_revision FROM targets WHERE id=?", (target,)).fetchone()[0]
        binding = [row[name] for name in ("id", "address", "port", "linux_user", "socket_path", "host_key")]
        digest = hmac.digest(
            self.key,
            json.dumps(
                ["thread-binding-v1", target, owner.workspace_id, owner.user_id, revision, binding]
            ).encode(),
            "sha256",
        ).hex()
        if entry.thread_memory.binding and entry.thread_memory.binding != digest:
            # Config changes also apply to already attached threads.
            for state in entry.manager.states.values():
                state.restore_dismissals(None)
            entry.thread_memory.dismissals.clear()
            entry.thread_memory.has_dismissals = None
        entry.thread_memory.binding = digest
        return self.observed_scope(entry)

    def observed_scope(self, entry):
        owner, target = entry.owner, entry.target
        return ThreadScope(
            target,
            entry.manager.epoch,
            owner.workspace_id,
            owner.user_id,
            self.scope_key(owner, target, entry.usage.observed_account_scope()),
            entry.thread_memory.binding,
        )

    def _memory(self, scope):
        entry = self.connections.active.get(scope.target)
        if not entry or not entry.online or not entry.manager.synchronized or self.scope(entry) != scope:
            raise StaleScope("环境或账户已变化。")
        return entry.thread_memory

    async def restore_dismissals(self, entry, state):
        await restore_dismissals(self, entry, state)

    async def dismiss(self, entry, state, req, before_send):
        await dismiss(self, entry, state, req, before_send)

    async def save_terminal(
        self, scope, thread, slot, instance, state, observed_at, *, expected_instance=...
    ):
        if (
            type(slot) is not int
            or not 1 <= slot <= 4
            or not isinstance(instance, str)
            or not re.fullmatch("[a-f0-9]{32}", instance)
            or state not in {"active", "idle", "unknown", "ended"}
            or type(observed_at) is not int
            or not 0 < observed_at < 2**53
        ):
            raise ValueError("Invalid terminal observation")
        memory = self._memory(scope)
        if thread in memory.deleted:
            return False
        item = dict(slot=slot, instance=instance, state=state, confirmedAt=observed_at)
        if scope.account:
            return await asyncio.to_thread(_save_terminal, self.path, scope, thread, item, expected_instance)
        records = memory.terminals
        key = (scope.binding, thread)
        if not _accept(records.get(key, {}).get(slot), instance, state, observed_at, expected_instance):
            return False
        records.setdefault(key, {})[slot] = item
        if len(records) > 512:
            del records[next(iter(records))]
        return True

    async def has_terminals(self, scope, thread_ids):
        """Internal existence check for a single, lazy identity probe per populated target."""
        threads = tuple(set(thread_ids) - self._memory(scope).deleted)
        return bool(threads) and await asyncio.to_thread(
            _load_terminals, self.path, scope, threads, exists=True
        )

    async def load_terminals(self, scope, thread_ids):
        memory = self._memory(scope)
        threads = tuple(set(thread_ids) - memory.deleted)
        if not threads:
            return {}
        if scope.account:
            rows = await asyncio.to_thread(_load_terminals, self.path, scope, threads)
            self._memory(scope)
            return {thread: items for thread, items in rows.items() if thread not in memory.deleted}
        return {
            thread: [dict(items[slot]) for slot in sorted(items)]
            for thread in threads
            if (items := memory.terminals.get((scope.binding, thread)))
        }
