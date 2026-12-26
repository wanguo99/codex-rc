"""Scoped model catalog, explicit settings updates, and read-only usage snapshots."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from time import monotonic, time
from typing import Literal

from .domain import ThreadFacts
from .rpc import RpcError
from .sessions import SessionManager, Conflict, UncertainOperation


NativeIdentity = tuple[str, str] | Literal["none", "apiKey"]


class Usage:
    def __init__(self, manager: SessionManager):
        self.manager = manager
        self.cache: dict[str, tuple[str, float, dict | NativeIdentity | None]] = {}
        self.lock = asyncio.Lock()
        # The interaction card and its operation receipts each need a new
        # native probe. Neither should queue behind unrelated model/quota I/O.
        self._identity_slots = asyncio.Semaphore(4)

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

        return await self.provider_models(provider)

    async def provider_models(self, provider: str | None):
        async def fetch():
            rpc = self.manager.ensure_connected()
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

    async def permission_profiles(self, ident: str, *, require_ready=False):
        m = self.manager
        state = m.require(ident)
        rpc, epoch = m.ensure_connected(), m.epoch
        meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get("thread") or {}
        cwd = meta.get("cwd")
        if meta.get("id") != ident or not m.eligible(meta) or not isinstance(cwd, str) or not cwd:
            raise Conflict("无法确认此会话的工作目录。")
        if require_ready and not ThreadFacts.observe(meta).native_ready:
            raise Conflict("请先完成待处理交互并核对会话连接。")
        params = {"cwd": cwd, "limit": 100}
        items, seen = [], set()
        for _ in range(5):
            try:
                page = await rpc.call("permissionProfile/list", params)
            except RpcError as exc:
                if exc.code == -32601:
                    raise Conflict("当前 Codex 版本不支持选择权限模式。") from None
                raise
            for item in page.get("data", []):
                if isinstance(item.get("id"), str):
                    items.append(
                        {
                            "id": item["id"],
                            "description": item.get("description"),
                            "allowed": item.get("allowed") is True,
                        }
                    )
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if cursor in seen:
                raise Conflict("权限模式目录分页异常。")
            seen.add(cursor)
            params["cursor"] = cursor
        else:
            raise Conflict("权限模式目录超过上限。")
        if m.epoch != epoch or m.states.get(ident) is not state or not m.connected:
            raise Conflict("会话连接已变化。")
        return {"items": items, "current": state.summary()["permissionProfile"]}

    async def change_profile(
        self, ident: str, profile: str, *, before_send: Callable[[], None] | None = None
    ):
        m = self.manager
        state = m.require(ident)
        async with state.lock:
            rpc, epoch = m.ensure_connected(), m.epoch

            def check():
                facts = state.facts()
                if (
                    not facts.attached
                    or facts.pending_or_uncertain
                    or not facts.native_ready
                    or m.states.get(ident) is not state
                    or m.epoch != epoch
                    or m.rpc is not rpc
                    or not m.connected
                ):
                    raise Conflict("请先完成待处理交互并核对会话连接。")

            def claim():
                check()
                if before_send:
                    before_send()

            check()
            catalog = await self.permission_profiles(ident, require_ready=True)
            if not any(item["id"] == profile and item["allowed"] for item in catalog["items"]):
                raise Conflict("该权限模式不可用。")
            latest = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get(
                "thread", {}
            )
            if (
                latest.get("id") != ident
                or not m.eligible(latest)
                or not ThreadFacts.observe(latest).native_ready
            ):
                raise Conflict("会话状态已变化，请先完成待处理交互。")
            # The 0.173.0 protocol defines a named profile for subsequent turns.
            # Do not touch the current turn, pending approvals or runtime policy.
            await rpc.call(
                "thread/settings/update", {"threadId": ident, "permissions": profile}, before_send=claim
            )
            if m.epoch != epoch:
                raise UncertainOperation("权限设置结果未知。")
            m.changed()

    async def change(self, ident: str, fields: dict, *, before_send: Callable[[], None] | None = None):
        m = self.manager
        state = m.require(ident)
        if not fields or set(fields) - {"model", "effort", "serviceTier"}:
            raise Conflict("无可用的模型设置。")
        async with state.lock:
            rpc, epoch = m.ensure_connected(), m.epoch
            facts = state.facts()
            if not facts.attached or facts.pending_or_uncertain:
                raise Conflict("请等待会话同步或完成交互。")
            catalog = await self.models(ident)
            meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get(
                "thread", {}
            )
            if meta.get("id") != ident or not m.eligible(meta) or ThreadFacts.observe(meta).flags:
                raise Conflict("会话状态已变化。")
            model_name = fields.get("model") or meta.get("model") or state.settings.get("model")
            model = next((item for item in catalog["items"] if item.get("model") == model_name), None)
            if not model:
                raise Conflict("模型不在当前可用目录中。")
            efforts = {item.get("reasoningEffort") for item in model.get("supportedReasoningEfforts") or ()}
            if "effort" in fields and fields["effort"] not in efforts:
                raise Conflict("该模型不支持所选推理强度。")
            if (
                "serviceTier" in fields
                and fields["serviceTier"] is not None
                and fields["serviceTier"] not in {x.get("id") for x in model.get("serviceTiers") or ()}
            ):
                raise Conflict("该模型不支持所选服务档位。")
            if m.epoch != epoch or m.states.get(ident) is not state or state.facts().pending_or_uncertain:
                raise Conflict("会话或账户已变化。")

            def claim():
                facts = state.facts()
                if (
                    m.epoch != epoch
                    or m.rpc is not rpc
                    or m.states.get(ident) is not state
                    or not facts.attached
                    or facts.pending_or_uncertain
                ):
                    raise Conflict("会话或账户已变化。")
                if before_send:
                    before_send()

            await rpc.call(
                "thread/settings/update",
                {"threadId": ident, **fields},
                **({"before_send": claim} if before_send else {}),
            )
            if m.epoch != epoch:
                raise UncertainOperation("设置结果未知。")
            m.changed()

    @staticmethod
    async def read_identity(rpc, *, fresh, allow_accountless):
        result = await rpc.call("account/read", {"refreshToken": False})
        account = result.get("account")
        if allow_accountless and isinstance(result.get("requiresOpenaiAuth"), bool):
            if "account" in result and account is None:
                return "none"
            if isinstance(account, dict) and account.get("type") == "apiKey":
                return "apiKey"
        if not isinstance(account, dict) or account.get("type") != "chatgpt":
            return None
        user = Usage.identity_field(result.get("userId"))
        workspace = Usage.identity_field((result.get("workspaceRouting") or {}).get("chatgptAccountId"))
        if user and workspace:
            return user, workspace
        try:
            return await Usage.active_managed_identity(rpc, user, workspace)
        except (RpcError, TimeoutError):
            if fresh:
                raise
            return None

    async def account_identity(self, *, fresh=False, allow_accountless=False):
        async def fetch():
            return await self.read_identity(
                self.manager.ensure_connected(), fresh=fresh, allow_accountless=allow_accountless
            )

        # Never reuse a prior probe for write admission or receipt disclosure.
        # Regular readers may use the per-connection cache as before.
        key = "operation-account-identity" if allow_accountless else "private-account-identity"
        epoch = self.manager.epoch
        async with self._identity_slots if fresh else self.lock:
            if epoch != self.manager.epoch:
                raise Conflict("账户或连接已变化。")
            started = monotonic()
            hit = self.cache.get(key)
            if not fresh and hit and hit[0] == epoch and started - hit[1] < 30:
                return hit[2]
            identity = await fetch()
            if epoch != self.manager.epoch:
                raise Conflict("账户或连接已变化。")
            # Concurrent probes can finish in reverse order. Never roll the
            # cache back to evidence from an earlier request.
            latest = self.cache.get(key)
            if not latest or latest[0] != epoch or latest[1] <= started:
                self.cache[key] = (epoch, started, identity)
            elif latest[2] != identity:
                # Fresh checks cannot substitute evidence from another
                # request or authorize against a superseded principal.
                if fresh:
                    raise Conflict("账户或连接已变化。")
                return latest[2]
            return identity

    @staticmethod
    def identity_field(value):
        return value if isinstance(value, str) and value.strip() else None

    @staticmethod
    async def active_managed_identity(rpc, user, workspace):
        # The managed-session API can identify the selected workspace without
        # refreshing workspace memberships or selecting a different account.
        result = await rpc.call("accountSession/list", {"refreshWorkspaceMetadata": False}, timeout=3)
        active_id = Usage.identity_field(result.get("activeSessionId"))
        sessions = result.get("sessions")
        if not active_id or not isinstance(sessions, list):
            return None
        active = [s for s in sessions if isinstance(s, dict) and s.get("isActive") is True]
        if len(active) != 1 or active[0].get("sessionId") != active_id:
            return None
        active_user = Usage.identity_field(active[0].get("userId"))
        active_workspace = Usage.identity_field(active[0].get("selectedWorkspaceAccountId"))
        if not active_user or not active_workspace:
            return None
        if (user and active_user != user) or (workspace and active_workspace != workspace):
            return None
        return active_user, active_workspace

    async def account_scope(self):
        identity = await self.account_identity()
        return ":".join(identity) if identity else None

    def observed_account_scope(self) -> str | None:
        """Identify derived data for an event without blocking the RPC reader.

        This is evidence for the current connection only. It must never replace
        a live account check for reading a session or authorizing a command.
        """
        recent = max(
            (
                hit
                for key in ("private-account-identity", "operation-account-identity")
                if (hit := self.cache.get(key)) and hit[0] == self.manager.epoch
            ),
            key=lambda hit: hit[1],
            default=None,
        )
        return ":".join(recent[2]) if recent and isinstance(recent[2], tuple) else None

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
                    if isinstance(w, dict) and type(w.get("usedPercent")) in (int, float):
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
        ttl = 15 if refresh else 30
        return await self.cached("limits", fetch, ttl=ttl)

    async def quota_recovery(self):
        limits = await self.limits(refresh=True)
        groups = limits["items"]
        group = next((item for item in groups if item["id"] == "codex"), None)
        if group is None and len(groups) == 1:
            group = groups[0]
        if not group or not group["windows"]:
            return "unavailable"
        if group["reached"] or any(w["usedPercent"] >= 100 for w in group["windows"]):
            return "waiting"
        if not all(0 <= w["usedPercent"] < 100 for w in group["windows"]):
            return "unavailable"
        return "ready"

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
                and isinstance(x.get("startDate"), str)
                and isinstance(x.get("tokens"), (int, float))
            ]
            return {"available": True, "summary": summary, "daily": daily[-90:]}

        return await self.cached("activity", fetch, ttl=120)
