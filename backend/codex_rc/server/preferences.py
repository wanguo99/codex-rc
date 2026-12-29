"""Target and verified-account-scoped preference CAS; no private message content."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from collections import Counter
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from ..domain import StaleScope, Conflict
from ..rpc import RpcError
from .appearance import read_appearance
from .catalog import TargetReadUnavailable
from .schemas import StrictBody
from .personal import PREFERENCE_RETRY_DELAYS, personal_busy, personal_db, thread_deleted
from .session_order import SessionOrderWrite, write_session_order
from .thread_store import ThreadStore
from .thread_preferences import (
    MAX_MANUAL_ORDER,
    ManualRanks,
    StoredPreferences,
    TargetPreferences,
    ThreadId,
    ThreadPreferenceCleanup,
)


class PreferenceWrite(StrictBody):
    connectionEpoch: str = Field(min_length=1, max_length=128)
    scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    revision: int = Field(ge=0)
    data: TargetPreferences


class PreferenceView(BaseModel):
    targetId: str
    epoch: str
    scope: str | None
    revision: int
    writable: bool
    data: TargetPreferences
    manualRanks: ManualRanks = Field(
        default_factory=dict,
        max_length=MAX_MANUAL_ORDER,
        exclude_if=lambda ranks: not ranks,
        description="Server-assigned manual slots within the signed-in workspace. Only this target and account's IDs.",
    )


class ReadingMark(StrictBody):
    turn: str = Field(max_length=512)
    item: str = Field(max_length=512)
    offset: float = Field(allow_inf_nan=False)
    pages: int = Field(ge=1)
    width: int = Field(ge=0)
    block: int = Field(ge=-1)
    fraction: float = Field(ge=0, le=1)


class ReadingView(StrictBody):
    revision: int = Field(ge=0)
    mark: ReadingMark | None


class ReadingChanged(Conflict):
    code = "READING_POSITION_CHANGED"


class ReadingDisabled(Conflict):
    code = "READING_SYNC_DISABLED"


class PreferenceService:
    def __init__(self, connections, key):
        self.connections = connections
        self.registry = connections.registry
        self.repo = self.registry.repo
        self.key = key
        self._next_slow_log = 0.0

    async def scope(self, owner, target, entry, epoch):
        account = await entry.usage.account_scope()
        self.check(owner, target, entry, epoch)
        return self.scope_key(owner, target, account)

    def scope_key(self, owner, target, account):
        if not account:
            return None
        return hmac.new(
            self.key,
            json.dumps(
                ["central-preferences-v1", owner.workspace_id, owner.user_id, target, account],
                separators=(",", ":"),
            ).encode(),
            hashlib.sha256,
        ).hexdigest()

    def check(self, owner, target, entry, epoch):
        if self.connections.reader(owner, target) is not entry or entry.manager.epoch != epoch:
            raise StaleScope("环境或账户已变化。")

    @staticmethod
    def check_removals(manager, identities, sequence):
        # A thread/list reply can be older than a notification already handled
        # by the reader. CAS alone cannot detect a deletion before the first pin.
        if any(manager.removed_at.get(ident, 0) > sequence for ident in identities):
            raise StaleScope("会话已变化，请刷新后重试。")

    def check_write(self, owner, target, entry, epoch, ids, sequence):
        self.check(owner, target, entry, epoch)
        if entry.manager.allowlist:
            raise Conflict("受限会话范围内不覆盖账户共享偏好。")
        self.check_removals(entry.manager, ids, sequence)

    async def recheck_write(self, owner, target, entry, expected, ids, sequence):
        # Even a first write can outlive the account captured by a cached
        # preference read. Revalidate again after any storage contention.
        self.check_write(owner, target, entry, expected.connectionEpoch, ids, sequence)
        identity = await entry.usage.account_identity(fresh=True)
        self.check_write(owner, target, entry, expected.connectionEpoch, ids, sequence)
        scope = self.scope_key(owner, target, ":".join(identity) if identity else None)
        if not scope or not hmac.compare_digest(scope, expected.scope):
            raise StaleScope("账户作用域已变化。")

    def stored(self, db, owner, target, scope):
        row = db.execute(
            """SELECT revision,data FROM central_preferences
            WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?""",
            (target, owner.workspace_id, owner.user_id, scope),
        ).fetchone()
        return (
            (row["revision"], StoredPreferences.model_validate_json(row["data"], extra="ignore"))
            if row
            else (0, StoredPreferences())
        )

    def view(self, target, epoch, scope, revision, data):
        return {
            "targetId": target,
            "epoch": epoch,
            "scope": scope,
            "revision": revision,
            "writable": scope is not None,
            "data": TargetPreferences(pins=data.pins, manualOrder=data.manualOrder, seen=data.seen),
            "manualRanks": data.manualRanks,
        }

    async def read(self, owner, target, entry, epoch, *, queued_at=None):
        started = monotonic()
        account_done = None
        try:
            scope = await self.scope(owner, target, entry, epoch)
            account_done = monotonic()
            return self._read_view(owner, target, entry, epoch, scope)
        finally:
            # Include cancelled lookups without logging account or target data.
            now = monotonic()
            if queued_at is not None and now - queued_at >= 2 and now >= self._next_slow_log:
                self._next_slow_log = now + 30
                logging.getLogger(__name__).warning(
                    "Slow preference GET queue_ms=%.0f account_ms=%.0f total_ms=%.0f",
                    (started - queued_at) * 1000,
                    ((account_done or now) - started) * 1000,
                    (now - queued_at) * 1000,
                )

    def _read_view(self, owner, target, entry, epoch, scope):
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            revision, data = self.stored(db, owner, target, scope) if scope else (0, StoredPreferences())
        # A previously unrestricted connection may now list only some threads.
        # Project all four collections consistently without rewriting the owner's data.
        if allowed := entry.manager.allowlist:
            data = StoredPreferences(
                pins=[i for i in data.pins if i in allowed],
                manualOrder=[i for i in data.manualOrder if i in allowed],
                seen={i: v for i, v in data.seen.items() if i in allowed},
                manualRanks={i: n for i, n in data.manualRanks.items() if i in allowed},
            )
        return {
            **self.view(target, epoch, scope, revision, data),
            "writable": bool(scope and not entry.manager.allowlist),
        }

    async def catalog_pins(self, owner, target, entry):
        # Avoid a native account probe on connections without saved preferences.
        with self.repo.db() as db:
            saved = db.execute(
                """SELECT 1 FROM central_preferences
                WHERE target_id=? AND workspace_id=? AND user_id=? LIMIT 1""",
                (target, owner.workspace_id, owner.user_id),
            ).fetchone()
        if not saved:
            return ()
        view = await self.read(owner, target, entry, entry.manager.epoch)
        return tuple(ident for ident in view["data"].pins if entry.manager.allowed(ident))

    async def write(self, owner, target, entry, epoch, body):
        if body.connectionEpoch != epoch:
            raise StaleScope("环境连接已变化。")
        sequence = entry.manager.last_seq
        scope = await self.scope(owner, target, entry, epoch)
        if not scope or not hmac.compare_digest(scope, body.scope):
            raise StaleScope("账户作用域已变化。")
        if entry.manager.allowlist:
            raise Conflict("受限会话范围内不覆盖账户共享偏好。")
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            revision, old = self.stored(db, owner, target, scope)
        if body.revision != revision:
            raise Conflict("其他设备已更新偏好，请刷新后重试。")
        changed_pins = set(old.pins) ^ set(body.data.pins)
        data = StoredPreferences(
            pins=list(dict.fromkeys(body.data.pins)),
            manualOrder=list(dict.fromkeys(body.data.manualOrder)),
            seen=body.data.seen,
            manualRanks={ident: rank for ident, rank in old.manualRanks.items() if ident not in changed_pins},
        )
        m = entry.manager
        verified = {
            ident
            for ident in m.verified
            if ident in m.states
            and m.eligible(m.states[ident].metadata)
            and not m.states[ident].metadata.get("ephemeral")
        }
        refs, existing = data.refs(), old.refs()
        added = refs - existing
        fresh = sorted(added - verified)
        if len(fresh) > 500:
            raise Conflict("待验证的会话偏好过多。")
        valid = existing | verified
        for start in range(0, len(fresh), 100):
            ids = fresh[start : start + 100]
            for archived in (False, True):
                params = m.saved_params()
                params.update(includedThreadIds=ids, archived=archived, limit=100, useStateDbOnly=True)
                page = await entry.rpc.call("thread/list", params)
                self.check(owner, target, entry, epoch)
                valid.update(
                    t["id"]
                    for t in page.get("data", [])
                    if t.get("id") in ids and m.eligible(t) and not t.get("ephemeral")
                )
        if refs - valid:
            raise Conflict("部分会话不在当前账户的授权目录中。")
        # The deletion check may collide with another connection initializing
        # the personal store. Release the repository lock before waiting. Never
        # repeat thread/list or replay a completed write.
        for delay in PREFERENCE_RETRY_DELAYS:
            await self.recheck_write(owner, target, entry, body, refs, sequence)
            try:
                self._commit_preferences(owner, target, scope, revision, data, added)
                break
            except HTTPException as exc:
                if delay is None or not personal_busy(exc):
                    raise
            await asyncio.sleep(delay)
        m.preferences_revision += 1
        m.changed()
        return self.view(target, epoch, scope, revision + 1, data)

    def _commit_preferences(self, owner, target, scope, revision, data, added):
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.checked_preferences(db, owner, target, scope, revision)
            # A cleanup writes the deletion marker before taking this same
            # writer lock. A late first pin must not sneak in after cleanup.
            if added:
                with personal_db(self.repo.path, timeout=0) as personal:
                    self.check_deleted(personal, target, scope, added)
            self.store(db, owner, target, scope, revision, data)

    def checked_preferences(self, db, owner, target, scope, revision):
        self.registry.owned(db, owner, target)
        current, data = self.stored(db, owner, target, scope)
        if current != revision:
            raise Conflict("其他设备已更新偏好，请刷新后重试。")
        return data

    @staticmethod
    def check_deleted(personal, target, scope, ids):
        removed = personal.execute(
            "SELECT thread FROM thread_deletions WHERE target=? AND scope=?", (target, scope)
        )
        if not ids.isdisjoint(row[0] for row in removed):
            raise StaleScope("会话已删除，请刷新。")

    @staticmethod
    def store(db, owner, target, scope, revision, data):
        db.execute(
            """INSERT INTO central_preferences VALUES (?,?,?,?,?,?)
            ON CONFLICT(target_id,workspace_id,user_id,account_scope) DO UPDATE SET
            revision=excluded.revision,data=excluded.data""",
            (target, owner.workspace_id, owner.user_id, scope, revision + 1, data.model_dump_json()),
        )

    async def reading(self, owner, target, entry, epoch, ident, archived, expected, account, change):
        m = entry.manager
        if epoch != expected or (m.allowlist and ident not in m.allowlist):
            raise StaleScope("会话范围已变化。")
        sequence = m.last_seq
        scope = await self.scope(owner, target, entry, epoch)
        if not scope or scope != account:
            raise StaleScope("账户作用域已变化。")
        if ident not in m.verified or ident not in m.states or not m.eligible(m.states[ident].metadata):
            params = m.saved_params()
            params.update(includedThreadIds=[ident], archived=archived, limit=1, useStateDbOnly=True)
            page = await entry.rpc.call("thread/list", params)
            self.check(owner, target, entry, epoch)
            if not any(t.get("id") == ident and m.eligible(t) for t in page.get("data", [])):
                raise HTTPException(404, "会话不可用。")
        self.check_removals(m, (ident,), sequence)
        with self.repo.db() as state_db:
            self.registry.require_active(state_db, owner)
            self.registry.owned(state_db, owner, target)
            # Serialize a write with the opt-out, and use a single snapshot on GET.
            # Never wait on another SQLite writer while holding the repository lock.
            with personal_db(self.repo.path, timeout=0) as db:
                key = (target, scope, ident, archived)
                db.execute("BEGIN IMMEDIATE" if change else "BEGIN")
                if thread_deleted(db, target, scope, ident):
                    raise StaleScope("会话已删除，请刷新。")
                settings = read_appearance(db, self.repo.path, owner).settings
                if settings and not settings.syncReading:
                    raise ReadingDisabled("已关闭跨设备阅读进度同步。")
                row = db.execute(
                    "SELECT revision,mark FROM reading WHERE target=? AND scope=? AND thread=? AND archived=?",
                    key,
                ).fetchone()
                revision = row[0] if row else 0
                if change is None:
                    return ReadingView(
                        revision=revision,
                        mark=ReadingMark.model_validate_json(row[1]) if row and row[1] else None,
                    )
                if change.revision != revision:
                    raise ReadingChanged("阅读位置已变更。")
                if change.mark or (row and row[1]):
                    revision += 1
                    db.execute(
                        "INSERT OR REPLACE INTO reading VALUES(?,?,?,?,?,?)",
                        (*key, revision, change.mark.model_dump_json() if change.mark else None),
                    )
                return ReadingView(revision=revision, mark=change.mark)


class PreferenceSlots:
    """Bound short mobile bursts without reserving a global slot for a busy target."""

    WAIT_SECONDS = 0.75
    MAX_WAITING = 32
    PER_USER_WAITING = 8
    PER_TARGET_WAITING = 4

    def __init__(self):
        self.active: Counter[str] = Counter()
        self.waiting: dict[asyncio.Future, tuple[str, str]] = {}

    def _available(self, target):
        return self.active[target] < 2 and self.active.total() < 16

    def _release(self, target):
        self.active[target] -= 1
        if not self.active[target]:
            del self.active[target]
        # Reserve before waking. New arrivals cannot bypass an eligible earlier
        # request; a saturated target cannot stall requests to other targets.
        for waiter, (_, queued) in tuple(self.waiting.items()):
            if not waiter.done() and self._available(queued):
                del self.waiting[waiter]
                self.active[queued] += 1
                waiter.set_result(None)
                break

    @asynccontextmanager
    async def acquire(self, user, target, *, readonly):
        def busy():
            return HTTPException(
                429, "偏好同步请求过多。", headers={"Retry-After": "1"} if readonly else None
            )

        waiter = None
        if self._available(target):
            self.active[target] += 1
        else:
            if (
                len(self.waiting) >= self.MAX_WAITING
                or sum(uid == user for uid, _ in self.waiting.values()) >= self.PER_USER_WAITING
                or sum(key == target for _, key in self.waiting.values()) >= self.PER_TARGET_WAITING
            ):
                raise busy()
            waiter = asyncio.get_running_loop().create_future()
            self.waiting[waiter] = (user, target)
        try:
            if waiter is not None:
                try:
                    async with asyncio.timeout(self.WAIT_SECONDS):
                        await waiter
                except TimeoutError:
                    raise busy() from None
            yield waiter is not None
        finally:
            # Cancellation may race a reservation, before await resumes.
            if waiter is None or self.waiting.pop(waiter, None) is None:
                self._release(target)


def install_preference_routes(app, service: PreferenceService, require):
    connections = service.connections
    connections.thread_store = ThreadStore(service)
    connections.thread_cleanup = ThreadPreferenceCleanup(connections, service.scope_key)
    slots = PreferenceSlots()

    async def run(owner, target, body=None, reading=None):
        try:
            entry = connections.reader(owner, target)
        except Conflict:
            # A pre-restart tab can arrive during the existing WSS restore.
            # Never initiate a connection, wait on writes or follow a replacement.
            if body is not None or reading is not None:
                raise
            try:
                async with asyncio.timeout(1.5):
                    pending = await connections.pending_restore(target)
                    if (
                        pending is None
                        or not pending.automatic
                        or pending.owner.user_id != owner.user_id
                        or pending.owner.workspace_id != owner.workspace_id
                    ):
                        raise
                    if not pending.online:
                        await pending.verification_done.wait()
            except TimeoutError:
                raise Conflict("运行环境仍在连接，请稍后重试。") from None
            entry = connections.reader(owner, target)
            if entry is not pending:
                raise StaleScope("运行环境连接已变化。")
        epoch = entry.manager.epoch
        readonly = body is None and (reading is None or reading[-1] is None)
        queued_at = monotonic()
        try:
            async with asyncio.timeout(20), slots.acquire(owner.user_id, target, readonly=readonly) as waited:
                if waited:
                    service.check(owner, target, entry, epoch)
                if reading:
                    return await service.reading(owner, target, entry, epoch, *reading)
                if body is None:
                    return await service.read(owner, target, entry, epoch, queued_at=queued_at)
                return await service.write(owner, target, entry, epoch, body)
        except (RpcError, ConnectionError, TimeoutError):
            raise TargetReadUnavailable() from None

    @app.get("/api/v2/targets/{target_id}/preferences", response_model=PreferenceView)
    async def read(target_id: str, request: Request):
        return await run(require(request), target_id)

    @app.patch("/api/v2/targets/{target_id}/preferences", response_model=PreferenceView)
    async def write(target_id: str, body: PreferenceWrite, request: Request):
        return await run(require(request), target_id, body)

    @app.patch("/api/v2/session-order", response_model=list[PreferenceView])
    async def reorder_sessions(body: SessionOrderWrite, request: Request):
        """Order a visible subset of one pin tier atomically. Returns targets in request order."""
        owner = require(request)
        try:
            async with asyncio.timeout(20):
                return await write_session_order(service, owner, body, slots)
        except (RpcError, ConnectionError, TimeoutError):
            raise TargetReadUnavailable() from None

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/reading", response_model=ReadingView)
    async def get_reading(
        target_id: str, thread_id: ThreadId, request: Request, epoch: str, scope: str, archived: bool = False
    ):
        return await run(require(request), target_id, reading=(thread_id, archived, epoch, scope, None))

    @app.patch("/api/v2/targets/{target_id}/threads/{thread_id}/reading", response_model=ReadingView)
    async def save_reading(
        target_id: str,
        thread_id: ThreadId,
        request: Request,
        epoch: str,
        scope: str,
        body: ReadingView,
        archived: bool = False,
    ):
        return await run(require(request), target_id, reading=(thread_id, archived, epoch, scope, body))
