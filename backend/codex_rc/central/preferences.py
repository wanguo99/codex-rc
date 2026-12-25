"""Target and verified-account-scoped preference CAS; no private message content."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from ..domain import StaleScope, Conflict
from ..rpc import RpcError
from .catalog import TargetReadUnavailable
from .schemas import StrictBody
from .personal import personal_db

ThreadId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
SeenVersion = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}$")]


class TargetPreferences(StrictBody):
    pins: list[ThreadId] = Field(default_factory=list, max_length=100)
    manualOrder: list[ThreadId] = Field(default_factory=list, max_length=2000)
    seen: dict[ThreadId, SeenVersion | None] = Field(default_factory=dict, max_length=2000)

    def refs(self):
        return set(self.pins) | set(self.manualOrder) | set(self.seen)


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


class CentralPreferences:
    def __init__(self, connections, key):
        self.connections = connections
        self.registry = connections.registry
        self.repo = self.registry.repo
        self.key = key

    async def scope(self, owner, target, entry, epoch):
        account = await entry.usage.account_scope()
        self.check(owner, target, entry, epoch)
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

    def stored(self, db, owner, target, scope):
        row = db.execute(
            """SELECT revision,data FROM central_preferences
            WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?""",
            (target, owner.workspace_id, owner.user_id, scope),
        ).fetchone()
        return (
            (row["revision"], TargetPreferences.model_validate_json(row["data"], extra="ignore"))
            if row
            else (0, TargetPreferences())
        )

    def view(self, target, epoch, scope, revision, data):
        return {
            "targetId": target,
            "epoch": epoch,
            "scope": scope,
            "revision": revision,
            "writable": scope is not None,
            "data": data,
        }

    async def read(self, owner, target, entry, epoch):
        scope = await self.scope(owner, target, entry, epoch)
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            revision, data = self.stored(db, owner, target, scope) if scope else (0, TargetPreferences())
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
        data = TargetPreferences(
            pins=list(dict.fromkeys(body.data.pins)),
            manualOrder=list(dict.fromkeys(body.data.manualOrder)),
            seen=body.data.seen,
        )
        m = entry.manager
        verified = {
            ident
            for ident in m.verified
            if ident in m.states
            and m.eligible(m.states[ident].metadata)
            and not m.states[ident].metadata.get("ephemeral")
        }
        fresh = sorted(data.refs() - old.refs() - verified)
        if len(fresh) > 500:
            raise Conflict("待验证的会话偏好过多。")
        valid = old.refs() | verified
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
        if data.refs() - valid:
            raise Conflict("部分会话不在当前账户的授权目录中。")
        # Recheck the actual account/connection and CAS inside the transaction, not just before upstream reads.
        self.check(owner, target, entry, epoch)
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            current, _ = self.stored(db, owner, target, scope)
            if current != revision:
                raise Conflict("其他设备已更新偏好，请刷新后重试。")
            db.execute(
                """INSERT INTO central_preferences VALUES (?,?,?,?,?,?)
                ON CONFLICT(target_id,workspace_id,user_id,account_scope) DO UPDATE SET
                revision=excluded.revision,data=excluded.data""",
                (target, owner.workspace_id, owner.user_id, scope, revision + 1, data.model_dump_json()),
            )
        m.preferences_revision += 1
        m.changed()
        return self.view(target, epoch, scope, revision + 1, data)

    async def reading(self, owner, target, entry, epoch, ident, archived, expected, account, change):
        m = entry.manager
        if epoch != expected or (m.allowlist and ident not in m.allowlist):
            raise StaleScope("会话范围已变化。")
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
        with self.repo.db() as central:
            self.registry.require_active(central, owner)
            self.registry.owned(central, owner, target)
            with personal_db(self.repo.path) as db:
                key = (target, scope, ident, archived)
                if change:
                    db.execute("BEGIN IMMEDIATE")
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
                    raise Conflict("阅读位置已变更。")
                if change.mark or (row and row[1]):
                    revision += 1
                    db.execute(
                        "INSERT OR REPLACE INTO reading VALUES(?,?,?,?,?,?)",
                        (*key, revision, change.mark.model_dump_json() if change.mark else None),
                    )
                return ReadingView(revision=revision, mark=change.mark)

    def remove_thread(self, target, ident):
        with personal_db(self.repo.path) as personal:
            personal.execute("DELETE FROM reading WHERE target=? AND thread=?", (target, ident))
        with self.repo.db(write=True) as db:
            rows = db.execute("SELECT * FROM central_preferences WHERE target_id=?", (target,)).fetchall()
            for row in rows:
                data = TargetPreferences.model_validate_json(row["data"], extra="ignore")
                if ident not in data.refs():
                    continue
                data.pins = [i for i in data.pins if i != ident]
                data.manualOrder = [i for i in data.manualOrder if i != ident]
                data.seen.pop(ident, None)
                db.execute(
                    """UPDATE central_preferences SET revision=revision+1,data=?
                            WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?""",
                    (
                        data.model_dump_json(),
                        target,
                        row["workspace_id"],
                        row["user_id"],
                        row["account_scope"],
                    ),
                )
            db.execute("DELETE FROM central_push_mutes WHERE target_id=? AND thread_id=?", (target, ident))
        entry = self.connections.active.get(target)
        if entry:
            entry.manager.preferences_revision += 1
            entry.manager.changed()


def install_preference_routes(app, service, require):
    connections = service.connections
    readers: dict[str, int] = {}

    async def run(owner, target, body=None, reading=None):
        if readers.get(target, 0) >= 2 or sum(readers.values()) >= 16:
            raise HTTPException(429, "偏好同步请求过多。")
        entry = connections.reader(owner, target)
        epoch = entry.manager.epoch
        readers[target] = readers.get(target, 0) + 1
        try:
            async with asyncio.timeout(20):
                if reading:
                    return await service.reading(owner, target, entry, epoch, *reading)
                if body is None:
                    return await service.read(owner, target, entry, epoch)
                return await service.write(owner, target, entry, epoch, body)
        except (RpcError, ConnectionError, TimeoutError):
            raise TargetReadUnavailable() from None
        finally:
            readers[target] -= 1
            if not readers[target]:
                del readers[target]

    @app.get("/api/v2/targets/{target_id}/preferences", response_model=PreferenceView)
    async def read(target_id: str, request: Request):
        return await run(require(request), target_id)

    @app.patch("/api/v2/targets/{target_id}/preferences", response_model=PreferenceView)
    async def write(target_id: str, body: PreferenceWrite, request: Request):
        return await run(require(request), target_id, body)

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
