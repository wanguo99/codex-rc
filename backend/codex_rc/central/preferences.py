"""Target and verified-account-scoped preference CAS; no private message content."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from ..domain import StaleScope, Conflict
from ..rpc import RpcError
from ..session_tags import TagData
from ..preferences import PreferenceData
from .catalog import TargetReadUnavailable
from .schemas import StrictBody

ThreadId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
SeenVersion = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}$")]


class TargetPreferences(TagData):
    pins: list[ThreadId] = Field(default_factory=list, max_length=100)
    hidden: list[ThreadId] = Field(default_factory=list, max_length=1000)
    manualOrder: list[ThreadId] = Field(default_factory=list, max_length=2000)
    seen: dict[ThreadId, SeenVersion | None] = Field(default_factory=dict, max_length=2000)

    def refs(self):
        return (
            set(self.pins)
            | set(self.hidden)
            | set(self.manualOrder)
            | set(self.seen)
            | set(self.tagAssignments)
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
            (row["revision"], TargetPreferences.model_validate_json(row["data"]))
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

    @staticmethod
    def project_local(data, manager):
        def allowed(ident):
            return 0 < len(ident) <= 128 and manager.allowed(ident)

        tag_assignments = {i: v for i, v in data.tagAssignments.items() if allowed(i)}
        tag_ids = {tag for assigned in tag_assignments.values() for tag in assigned}
        return TargetPreferences(
            tags=[tag for tag in data.tags if not manager.allowlist or tag.id in tag_ids],
            pins=[i for i in data.pins if allowed(i)],
            hidden=[i for i in data.hidden if allowed(i)],
            manualOrder=[i for i in data.manualOrder if allowed(i)],
            tagAssignments=tag_assignments,
            seen={
                i: v
                for i, v in data.seen.items()
                if allowed(i) and (v is None or re.fullmatch("[0-9a-f]{24}", v))
            },
        )

    async def import_local(self, owner, target, entry, epoch, scope):
        if not entry.local or not scope or not self.registry.local.config.legacy_db:
            return
        with self.repo.db() as db:
            if db.execute(
                "SELECT 1 FROM local_preference_imports WHERE user_id=? AND source_scope=?",
                (owner.user_id, scope),
            ).fetchone():
                return
        account = await entry.usage.account_scope()
        self.check(owner, target, entry, epoch)
        if account is None:
            return
        record = self.registry.local.preference_source(account)
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            if (
                not db.execute(
                    "INSERT OR IGNORE INTO local_preference_imports VALUES (?,?)", (owner.user_id, scope)
                ).rowcount
                or record is None
            ):
                return
            source, revision, raw = record
            if not db.execute(
                "SELECT 1 FROM local_legacy_sources WHERE source_key=? AND user_id=?", (source, owner.user_id)
            ).fetchone():
                raise Conflict("旧 Local 数据归属已变化。")
            data = PreferenceData.model_validate_json(raw)
            # The Local format also stores obsolete manual groups. The shared
            # workspace derives directory grouping from the verified native metadata.
            imported = self.project_local(data, entry.manager)
            db.execute(
                """INSERT OR IGNORE INTO central_preferences
                   (target_id,workspace_id,user_id,account_scope,revision,data) VALUES (?,?,?,?,?,?)""",
                (target, owner.workspace_id, owner.user_id, scope, revision, imported.model_dump_json()),
            )

    async def read(self, owner, target, entry, epoch):
        scope = await self.scope(owner, target, entry, epoch)
        await self.import_local(owner, target, entry, epoch, scope)
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            revision, data = self.stored(db, owner, target, scope) if scope else (0, TargetPreferences())
        if entry.local and entry.manager.allowlist:
            data = self.project_local(data, entry.manager)
        return {
            **self.view(target, epoch, scope, revision, data),
            "writable": bool(scope and not entry.manager.allowlist),
        }

    async def write(self, owner, target, entry, epoch, body):
        if body.connectionEpoch != epoch:
            raise StaleScope("环境连接已变化。")
        scope = await self.scope(owner, target, entry, epoch)
        if not scope or not hmac.compare_digest(scope, body.scope):
            raise StaleScope("账户作用域已变化。")
        if entry.manager.allowlist:
            raise Conflict("受限会话范围内不覆盖账户共享偏好。")
        await self.import_local(owner, target, entry, epoch, scope)
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            revision, old = self.stored(db, owner, target, scope)
        if body.revision != revision:
            raise Conflict("其他设备已更新偏好，请刷新后重试。")
        body.data.validate_tags(old)
        m = entry.manager
        verified = {
            ident
            for ident in m.verified
            if ident in m.states
            and m.eligible(m.states[ident].metadata)
            and not m.states[ident].metadata.get("ephemeral")
        }
        fresh = sorted(body.data.refs() - old.refs() - verified)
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
        if body.data.refs() - valid:
            raise Conflict("部分会话不在当前账户的授权目录中。")
        data = body.data.model_copy(
            update={
                "pins": list(dict.fromkeys(body.data.pins)),
                "hidden": list(dict.fromkeys(body.data.hidden)),
                "manualOrder": list(dict.fromkeys(body.data.manualOrder)),
            }
        )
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

    def remove_thread(self, target, ident):
        with self.repo.db(write=True) as db:
            rows = db.execute("SELECT * FROM central_preferences WHERE target_id=?", (target,)).fetchall()
            for row in rows:
                data = TargetPreferences.model_validate_json(row["data"])
                if ident not in data.refs():
                    continue
                data.pins = [i for i in data.pins if i != ident]
                data.hidden = [i for i in data.hidden if i != ident]
                data.manualOrder = [i for i in data.manualOrder if i != ident]
                data.seen.pop(ident, None)
                data.tagAssignments.pop(ident, None)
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


def install_preference_routes(app, connections, require, key):
    service = CentralPreferences(connections, key)
    connections.on_thread_deleted = service.remove_thread
    readers: dict[str, int] = {}

    async def run(owner, target, body=None):
        if readers.get(target, 0) >= 2 or sum(readers.values()) >= 16:
            raise HTTPException(429, "偏好同步请求过多。")
        entry = connections.reader(owner, target)
        epoch = entry.manager.epoch
        readers[target] = readers.get(target, 0) + 1
        try:
            async with asyncio.timeout(20):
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
