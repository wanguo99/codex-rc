"""Account-scoped, revisioned UI preferences. Never stores messages or drafts."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from pydantic import BaseModel, ConfigDict, Field
from .auth import Auth
from .sessions import Conflict, SessionManager
from .session_tags import TagData


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=32)


class PreferenceData(TagData):
    model_config = ConfigDict(extra="forbid")
    pins: list[str] = Field(default_factory=list, max_length=100)
    manualOrder: list[str] = Field(default_factory=list, max_length=2000)
    hidden: list[str] = Field(default_factory=list, max_length=1000)
    groups: list[Group] = Field(default_factory=list, max_length=50)
    assignments: dict[str, str] = Field(default_factory=dict, max_length=2000)
    seen: dict[str, str | None] = Field(default_factory=dict, max_length=2000)


class PreferenceWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    data: PreferenceData
    scope: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    connectionEpoch: str | None = Field(None, min_length=1, max_length=128)


class Preferences:
    def __init__(self, auth: Auth, manager: SessionManager, usage):
        self.auth, self.manager, self.usage = auth, manager, usage
        with auth.db() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS preferences (scope TEXT PRIMARY KEY,revision INTEGER NOT NULL,data TEXT NOT NULL)"
            )
            conn.execute("CREATE TABLE IF NOT EXISTS rc_metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            conn.execute(
                "INSERT OR IGNORE INTO rc_metadata VALUES (?,?)",
                ("preference_scope_secret", secrets.token_hex(32)),
            )
            self.scope_key = bytes.fromhex(
                conn.execute(
                    "SELECT value FROM rc_metadata WHERE key=?", ("preference_scope_secret",)
                ).fetchone()[0]
            )
            conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES (2)")

    async def scope(self) -> str:
        key = await self.usage.account_scope()
        if not key:
            raise Conflict("当前账户没有可验证的同步作用域，界面设置仅保存在本机。")
        return hmac.new(self.scope_key, key.encode(), hashlib.sha256).hexdigest()

    def stored(self, scope):
        with self.auth.db() as conn:
            row = conn.execute("SELECT revision,data FROM preferences WHERE scope=?", (scope,)).fetchone()
        return (row[0], PreferenceData.model_validate_json(row[1])) if row else (0, PreferenceData())

    def project(self, data: PreferenceData):
        # Do not expose identifiers outside a configured restricted test/deployment scope.
        allowed = self.manager.allowed
        tag_assignments = {k: v for k, v in data.tagAssignments.items() if allowed(k)}
        used_tags = {tag for values in tag_assignments.values() for tag in values}
        return data.model_copy(
            update={
                "pins": [x for x in data.pins if allowed(x)],
                "manualOrder": [x for x in data.manualOrder if allowed(x)],
                "hidden": [x for x in data.hidden if allowed(x)],
                "assignments": {k: v for k, v in data.assignments.items() if allowed(k)},
                "tags": [tag for tag in data.tags if not self.manager.allowlist or tag.id in used_tags],
                "tagAssignments": tag_assignments,
                "seen": {k: v for k, v in data.seen.items() if allowed(k)},
            }
        )

    async def read(self):
        scope = await self.scope()
        revision, data = self.stored(scope)
        return {"scope": scope, "revision": revision, "data": self.project(data).model_dump()}

    def remove_thread(self, ident: str):
        changed = False
        with self.auth.db() as conn:
            for scope, revision, raw in conn.execute(
                "SELECT scope,revision,data FROM preferences"
            ).fetchall():
                data = PreferenceData.model_validate_json(raw)
                if ident not in set(data.pins) | set(data.hidden) | set(data.assignments) | set(
                    data.seen
                ) | set(data.manualOrder) | set(data.tagAssignments):
                    continue
                data.pins = [x for x in data.pins if x != ident]
                data.manualOrder = [x for x in data.manualOrder if x != ident]
                data.hidden = [x for x in data.hidden if x != ident]
                data.assignments.pop(ident, None)
                data.tagAssignments.pop(ident, None)
                data.seen.pop(ident, None)
                conn.execute(
                    "UPDATE preferences SET revision=?,data=? WHERE scope=?",
                    (revision + 1, data.model_dump_json(), scope),
                )
                changed = True
        if changed:
            self.manager.preferences_revision += 1

    async def write(self, body: PreferenceWrite):
        if self.manager.allowlist:
            raise Conflict("受限会话范围内不覆盖账户共享偏好。")
        epoch = self.manager.epoch
        if body.connectionEpoch is not None and body.connectionEpoch != epoch:
            raise Conflict("连接已变化，请重新加载偏好。")
        scope = await self.scope()
        if epoch != self.manager.epoch or (body.scope is not None and body.scope != scope):
            raise Conflict("账户已变化，请重新加载偏好。")
        old_revision, old = self.stored(scope)
        if body.revision != old_revision:
            raise Conflict("其他设备已更新偏好，请重新加载。")
        body.data.validate_tags(old)
        if "manualOrder" not in body.data.model_fields_set:
            body.data.manualOrder = old.manualOrder
        # Directory grouping is derived from cwd by current clients. Preserve
        # legacy manual organization only for rollback/older clients; a current
        # client omitting both fields must not erase unrelated stored data.
        if not {"groups", "assignments"} & body.data.model_fields_set:
            body.data.groups = old.groups
            body.data.assignments = old.assignments
        group_ids = {g.id for g in body.data.groups}
        if len(group_ids) != len(body.data.groups) or "ungrouped" in group_ids:
            raise Conflict("分组标识无效。")
        refs = (
            set(body.data.pins)
            | set(body.data.hidden)
            | set(body.data.assignments)
            | set(body.data.seen)
            | set(body.data.manualOrder)
            | set(body.data.tagAssignments)
        )
        if any(not r or len(r) > 128 for r in refs):
            raise Conflict("会话标识无效。")
        if any(v not in group_ids for v in body.data.assignments.values()):
            raise Conflict("分组不存在。")
        if any(
            v is not None and (len(v) != 24 or any(c not in "0123456789abcdef" for c in v))
            for v in body.data.seen.values()
        ):
            raise Conflict("已读标记无效。")
        previous = (
            set(old.pins)
            | set(old.hidden)
            | set(old.assignments)
            | set(old.seen)
            | set(old.manualOrder)
            | set(old.tagAssignments)
        )
        fresh = sorted(refs - previous - set(self.manager.verified))
        if len(fresh) > 500:
            raise Conflict("待验证的会话偏好过多，请分批整理。")
        valid = set(previous) | set(self.manager.verified)
        rpc = self.manager.ensure_connected()
        # A browser can import older preferences, but only current-account thread IDs are retained.
        for start in range(0, len(fresh), 100):
            ids = fresh[start : start + 100]
            for archived in (False, True):
                params = self.manager.saved_params()
                params.update(includedThreadIds=ids, archived=archived, limit=100)
                page = await rpc.call("thread/list", params)
                valid.update(
                    t["id"] for t in page.get("data", []) if self.manager.eligible(t) and t["id"] in ids
                )
        if epoch != self.manager.epoch:
            raise Conflict("账户已变化，请重试。")
        data = body.data.model_copy(
            update={
                "pins": [x for x in dict.fromkeys(body.data.pins) if x in valid],
                "manualOrder": [x for x in dict.fromkeys(body.data.manualOrder) if x in valid],
                "hidden": [x for x in dict.fromkeys(body.data.hidden) if x in valid],
                "assignments": {k: v for k, v in body.data.assignments.items() if k in valid},
                "tagAssignments": {k: v for k, v in body.data.tagAssignments.items() if k in valid},
                "seen": {k: v for k, v in body.data.seen.items() if k in valid},
            }
        )
        with self.auth.db() as conn:
            row = conn.execute("SELECT revision FROM preferences WHERE scope=?", (scope,)).fetchone()
            if (row[0] if row else 0) != old_revision:
                raise Conflict("其他设备已更新偏好，请重新加载。")
            conn.execute(
                "INSERT INTO preferences VALUES (?,?,?) ON CONFLICT(scope) DO UPDATE SET revision=excluded.revision,data=excluded.data",
                (scope, old_revision + 1, data.model_dump_json()),
            )
        self.manager.preferences_revision += 1
        self.manager.changed()
        return {"scope": scope, "revision": old_revision + 1, "data": data.model_dump()}


class PreferencesResponse(BaseModel):
    scope: str
    revision: int
    data: PreferenceData
    writable: bool = True
