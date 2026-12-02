"""Scoped model catalog, explicit settings updates, and read-only usage snapshots."""

from __future__ import annotations

import asyncio
from time import monotonic, time

from .rpc import RpcError
from .sessions import SessionManager, Conflict, UncertainOperation


class Usage:
    def __init__(self, manager: SessionManager):
        self.manager = manager
        self.cache: dict[str, tuple[str, float, dict]] = {}
        self.lock = asyncio.Lock()
        self.limits_revision = -1

    async def cached(self, key: str, fetch, ttl: int = 30):
        async with self.lock:
            epoch = self.manager.epoch
            hit = self.cache.get(key)
            if hit and hit[0] == epoch and monotonic() - hit[1] < ttl:
                return hit[2]
            value = await fetch()
            if epoch != self.manager.epoch:
                raise Conflict("账户或连接已变化。")
            if len(self.cache) > 32:
                self.cache.clear()
            self.cache[key] = (epoch, monotonic(), value)
            return value

    async def models(self, ident: str):
        m = self.manager
        state = m.require(ident)
        provider = state.metadata.get("modelProvider") or state.settings.get("modelProvider")

        async def fetch():
            rpc = m.ensure_connected()
            params = {"includeHidden": False, "limit": 100}
            if provider:
                params["modelProvider"] = provider
            items, cursors = [], set()
            while True:
                page = await rpc.call("model/list", params)
                for model in page.get("data", []):
                    if not model.get("hidden") and isinstance(model.get("model"), str):
                        items.append(
                            {
                                k: model[k]
                                for k in (
                                    "id",
                                    "model",
                                    "displayName",
                                    "description",
                                    "isDefault",
                                    "defaultReasoningEffort",
                                    "supportedReasoningEfforts",
                                    "serviceTiers",
                                    "defaultServiceTier",
                                    "inputModalities",
                                )
                                if k in model
                            }
                        )
                cursor = page.get("nextCursor")
                if not cursor:
                    break
                if cursor in cursors or len(items) >= 500:
                    raise Conflict("模型目录分页异常。")
                cursors.add(cursor)
                params["cursor"] = cursor
            return {"available": True, "items": items, "provider": provider}

        return await self.cached("models:" + str(provider), fetch, ttl=120)

    async def change(self, ident: str, fields: dict):
        m = self.manager
        state = m.require(ident)
        if not fields or set(fields) - {"model", "effort", "serviceTier"}:
            raise Conflict("无可用的模型设置。")
        async with state.lock:
            rpc, epoch = m.ensure_connected(), m.epoch
            if not state.attached or state.pending or state.pending_uncertain:
                raise Conflict("请等待会话同步或完成交互。")
            catalog = await self.models(ident)
            meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get(
                "thread", {}
            )
            if (
                meta.get("id") != ident
                or not m.eligible(meta)
                or (meta.get("status") or {}).get("activeFlags")
            ):
                raise Conflict("会话状态已变化。")
            model_name = fields.get("model") or meta.get("model") or state.settings.get("model")
            model = next((item for item in catalog["items"] if item.get("model") == model_name), None)
            if not model:
                raise Conflict("模型不在当前可用目录中。")
            efforts = {item.get("reasoningEffort") for item in model.get("supportedReasoningEfforts", [])}
            if "effort" in fields and fields["effort"] not in efforts:
                raise Conflict("该模型不支持所选推理强度。")
            if (
                "serviceTier" in fields
                and fields["serviceTier"] is not None
                and fields["serviceTier"] not in {x.get("id") for x in model.get("serviceTiers", [])}
            ):
                raise Conflict("该模型不支持所选服务档位。")
            if (
                m.epoch != epoch
                or m.states.get(ident) is not state
                or state.pending
                or state.pending_uncertain
            ):
                raise Conflict("会话或账户已变化。")
            await rpc.call("thread/settings/update", {"threadId": ident, **fields})
            if m.epoch != epoch:
                raise UncertainOperation("设置结果未知。")
            m.changed()

    async def account_scope(self):
        async def fetch():
            result = await self.manager.ensure_connected().call("account/read", {"refreshToken": False})
            account = result.get("account") or {}
            user = result.get("userId")
            workspace = (result.get("workspaceRouting") or {}).get("chatgptAccountId")
            return {
                "key": f"{user}:{workspace}"
                if account.get("type") == "chatgpt" and user and workspace
                else None
            }

        return (await self.cached("private-account-scope", fetch, ttl=30))["key"]

    async def account(self):
        async def fetch():
            rpc = self.manager.ensure_connected()
            result = await rpc.call("account/read", {"refreshToken": False})
            account = result.get("account") or {}
            return {"type": account.get("type"), "plan": account.get("planType"), "updatedAt": int(time())}

        return await self.cached("account", fetch)

    async def limits(self, refresh: bool = False):
        async def fetch():
            rpc = self.manager.ensure_connected()
            try:
                result = await rpc.call("account/rateLimits/read", {})
            except RpcError:
                return {"available": False, "items": [], "updatedAt": int(time())}
            groups = result.get("rateLimitsByLimitId") or {}
            if not groups and result.get("rateLimits"):
                group = result["rateLimits"]
                groups = {group.get("limitId") or "default": group}
            items = []
            for name, group in groups.items():
                if not isinstance(group, dict):
                    continue
                windows = []
                for key in ("primary", "secondary"):
                    w = group.get(key)
                    if isinstance(w, dict) and isinstance(w.get("usedPercent"), (int, float)):
                        windows.append(
                            {
                                "kind": key,
                                "usedPercent": w["usedPercent"],
                                "durationMinutes": w.get("windowDurationMins"),
                                "resetsAt": w.get("resetsAt"),
                            }
                        )
                items.append(
                    {
                        "id": name,
                        "label": group.get("limitName") or name,
                        "windows": windows,
                        "plan": group.get("planType"),
                        "reached": group.get("rateLimitReachedType"),
                    }
                )
            return {"available": bool(items), "items": items, "updatedAt": int(time())}

        # Manual refresh is coalesced too; no per-device high-frequency upstream polling.
        dirty = self.limits_revision != self.manager.usage_revision
        result = await self.cached("limits", fetch, ttl=15 if refresh or dirty else 30)
        hit = self.cache.get("limits")
        if hit and monotonic() - hit[1] < 1:
            self.limits_revision = self.manager.usage_revision
        return result

    async def activity(self):
        async def fetch():
            try:
                result = await self.manager.ensure_connected().call("account/usage/read", {})
            except RpcError:
                return {"available": False, "summary": {}, "daily": []}
            summary = {k: v for k, v in (result.get("summary") or {}).items() if isinstance(v, (int, float))}
            daily = [
                {"date": x.get("startDate"), "tokens": x.get("tokens")}
                for x in result.get("dailyUsageBuckets") or []
                if isinstance(x, dict)
            ]
            return {"available": True, "summary": summary, "daily": daily[-90:]}

        return await self.cached("activity", fetch, ttl=120)
