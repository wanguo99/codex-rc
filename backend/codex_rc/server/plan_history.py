"""Keep only the last accepted native checklist. Never infer steps from chat."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

from ..domain import StaleScope
from ..rpc import RpcError
from .personal import personal_db, thread_deleted

log = logging.getLogger(__name__)


def _key(scope, ident):
    return scope.target, scope.binding, ident, scope.account


def _context(key, confirmed_at):
    return json.dumps(["thread-plan-v1", *key, confirmed_at]).encode()


def _save(path, cipher, scope, ident, record):
    key = _key(scope, ident)
    if record:
        plan, confirmed_at = record
        nonce = secrets.token_bytes(12)
        ciphertext = cipher.encrypt(nonce, json.dumps(plan).encode(), _context(key, confirmed_at))
    with personal_db(path, timeout=0.2) as db:
        db.execute("BEGIN IMMEDIATE")
        if thread_deleted(db, scope.target, scope.account, ident):
            return
        if not record:
            db.execute("DELETE FROM thread_plans WHERE target=? AND binding=? AND thread=? AND scope=?", key)
            return
        db.execute(
            "INSERT OR REPLACE INTO thread_plans VALUES(?,?,?,?,?,?,?)",
            (*key, confirmed_at, nonce, ciphertext),
        )


def _available(path, scope, ident):
    # Used only to avoid an account RPC when this thread has no saved checklist.
    with personal_db(path, timeout=0.2) as db:
        return (
            db.execute(
                "SELECT 1 FROM thread_plans WHERE target=? AND binding=? AND thread=? LIMIT 1",
                (scope.target, scope.binding, ident),
            ).fetchone()
            is not None
        )


def _load(path, cipher, scope, ident):
    key = _key(scope, ident)
    with personal_db(path, timeout=0.2) as db:
        db.execute("BEGIN")
        if thread_deleted(db, scope.target, scope.account, ident):
            return None
        row = db.execute(
            """SELECT confirmed_at,nonce,ciphertext FROM thread_plans
               WHERE target=? AND binding=? AND thread=? AND scope=?""",
            key,
        ).fetchone()
    if row:
        confirmed_at, nonce, ciphertext = row
        return json.loads(cipher.decrypt(nonce, ciphertext, _context(key, confirmed_at))), confirmed_at


class PlanHistory:
    """A single ordered writer coalesces fast replacements, including explicit clears."""

    def __init__(self, store):
        self.store = store
        self.cipher = AESGCM(hmac.digest(store.key, b"codex-rc/personal/plan/v1", "sha256"))
        self.pending = {}
        self.worker = None

    def observe(self, entry, state):
        # Called by the native reader. No database work, RPC or untrusted text
        # parsing here. The domain has already validated every step and turn.
        memory = entry.thread_memory
        scope = self.store.observed_scope(entry)
        if state.id in memory.deleted:
            return
        plan = state.task_plan or state.last_plan
        at = state.plan_confirmed_at if state.task_plan else state.last_plan_confirmed_at
        record = (plan, at) if plan and at is not None else None
        key = (scope.binding, state.id)
        memory.plans.pop(key, None)
        memory.plans[key] = (scope.account, record)
        if len(memory.plans) > 32:
            del memory.plans[next(iter(memory.plans))]
        if not scope.account:
            return
        changed = (scope, state.id)
        if changed not in self.pending and len(self.pending) >= 128:
            log.warning("Plan history writer full")
            return
        self.pending[changed] = record
        if self.worker is None:
            self.worker = asyncio.create_task(self.run())

    async def run(self):
        try:
            while self.pending:
                key = next(iter(self.pending))
                scope, ident = key
                record = self.pending.pop(key)
                for delay in (0, 0.2, 0.5):
                    if delay:
                        await asyncio.sleep(delay)
                        if key in self.pending:
                            break
                    try:
                        await asyncio.to_thread(_save, self.store.path, self.cipher, scope, ident, record)
                        break
                    except Exception as exc:
                        log.warning("Plan history write unavailable (%s)", type(exc).__name__)
        finally:
            self.worker = None

    async def drain(self):
        if self.worker:
            await asyncio.shield(self.worker)

    async def lookup(self, entry, ident):
        """Caller also checks the authorized browser and read scope before and after."""
        memory = entry.thread_memory
        before = self.store.scope(entry)
        if ident in memory.deleted:
            return None
        try:
            cached = memory.plans.get((before.binding, ident))
            if cached is None and not await asyncio.to_thread(_available, self.store.path, before, ident):
                return None
            async with asyncio.timeout(3):
                identity = await entry.usage.account_identity(fresh=True, allow_accountless=True)
            if not identity:
                return None
            scope = self.store.scope(entry)
            if (
                scope.binding != before.binding
                or scope.epoch != before.epoch
                or (before.account and scope != before)
            ):
                raise StaleScope("环境或账号已变化。")
            # No evidence at event time means no disk persistence, even if a
            # later request happens to be able to resolve an account.
            cached = memory.plans.get((scope.binding, ident))
            if cached is not None and cached[0] == scope.account:
                return cached[1]
            if not scope.account:
                return None
            result = await asyncio.to_thread(_load, self.store.path, self.cipher, scope, ident)
            if self.store.scope(entry) != scope:
                raise StaleScope("环境或账号已变化。")
            return result
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
        except (RpcError, TimeoutError, ConnectionError, InvalidTag, ValueError, TypeError):
            # Missing optional history must not interfere with a live session.
            pass
        return None
