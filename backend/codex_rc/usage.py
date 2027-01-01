"""Scoped model catalog, explicit settings updates, and read-only usage snapshots."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from time import monotonic, time
from typing import Literal

from .collaboration import require_mode, verify_native_idle
from .domain import StaleScope, ThreadFacts
from .rpc import RpcError
from .sessions import SessionManager, Conflict, UncertainOperation
from .workspaces import Workspaces


NativeIdentity = tuple[str, str] | Literal["none", "apiKey"]
MODE_NOTIFICATION_SECONDS = 2


class NativeAccountChanged(StaleScope):
    """An established native account no longer owns this connection epoch."""


class Usage:
    def __init__(self, manager: SessionManager):
        self.manager = manager
        self._identity_request = 0
        self._latest_identity: tuple[int, str, NativeIdentity | None] | None = None
        self._verified_account: tuple[str, tuple[str, str], int] | None = None
        self.cache: dict[str, tuple[str, float, dict | NativeIdentity | None]] = {}
        self.lock = asyncio.Lock()
        # Keep ordinary identity reads single-flight, even when a quota or
        # model lookup is blocked. Fresh authorization checks still bypass it.
        self._identity_lock = asyncio.Lock()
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
                    if not isinstance(model, dict) or model.get("hidden"):
                        continue
                    name = model.get("model")
                    if not isinstance(name, str) or not name.strip():
                        continue
                    item = {
                        k: model[k]
                        for k in (
                            "id",
                            "model",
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
                    label = model.get("displayName")
                    item["displayName"] = label if isinstance(label, str) and label.strip() else name
                    items.append(item)
                cursor = page.get("nextCursor")
                if not cursor:
                    break
                if cursor in cursors or len(items) >= 500:
                    raise Conflict("模型目录分页异常。")
                cursors.add(cursor)
                params["cursor"] = cursor
            return {"available": True, "items": items, "provider": provider}

        return await self.cached("models:" + str(provider), fetch, ttl=120)

    async def collaboration(self, ident: str) -> dict:
        """Read capabilities for this connection and observed mode for this thread."""
        m = self.manager
        state = m.require(ident)
        rpc, epoch = m.ensure_connected(), m.epoch

        async def fetch():
            if m.rpc is not rpc or m.epoch != epoch:
                raise Conflict("会话连接已变化。")
            try:
                result = await rpc.call("collaborationMode/list", {})
            except RpcError as exc:
                if exc.code == -32601:
                    return {"supported": False}
                raise
            masks = result.get("data") if isinstance(result, dict) else None
            supported = isinstance(masks, list) and all(
                any(isinstance(mask, dict) and mask.get("mode") == mode for mask in masks)
                for mode in ("default", "plan")
            )
            return {"supported": supported}

        capabilities = await self.cached("collaboration", fetch, ttl=120)
        if m.epoch != epoch or m.rpc is not rpc or not m.connected or m.require(ident) is not state:
            raise Conflict("会话连接已变化。")
        revision = state.collaboration.verified_revision(state)
        return {
            "mode": state.collaboration.mode if state.attached else None,
            "revision": revision,
            "supported": capabilities["supported"] and revision is not None,
        }

    async def switch_mode(
        self,
        ident: str,
        mode: str,
        expected_revision: str,
        *,
        expected_proposal_revision: str | None = None,
        before_send: Callable[[], None] | None = None,
    ) -> str:
        if mode not in ("default", "plan") or (expected_proposal_revision is not None and mode != "default"):
            raise Conflict("不支持该模式操作。")
        m = self.manager
        state = m.require(ident)
        async with state.lock:
            rpc, epoch = m.ensure_connected(), m.epoch
            current = state.collaboration
            activity_seq = current.activity_seq
            previous = "plan" if mode == "default" else "default"

            def connected():
                return (
                    m.epoch == epoch
                    and m.rpc is rpc
                    and m.connected
                    and m.synchronized
                    and m.states.get(ident) is state
                    and m.allowed(ident)
                    and ident in m.verified
                )

            def check():
                if not connected():
                    raise Conflict("会话连接已变化。")
                # Only a thread/start response can carry a revision with no observed mode.
                first_plan = mode == "plan" and current.mode is None
                require_mode(state, None if first_plan else previous, expected_revision)
                if expected_proposal_revision is not None and (
                    not expected_proposal_revision or expected_proposal_revision != state.proposals.revision
                ):
                    raise Conflict("方案已变化，请重新核对。")
                if current.activity_seq != activity_seq:
                    raise Conflict("会话或任务目标已变化，请重新核对。")

            check()
            if not (await self.collaboration(ident))["supported"]:
                raise Conflict("当前会话不支持切换 Plan 模式。")
            check()
            try:
                goal = (await Workspaces(m).goal(ident))["goal"]
            except RpcError as exc:
                if exc.code != -32601 and exc.reason != "goals_disabled":
                    raise
                if expected_proposal_revision is not None:
                    raise Conflict("当前 Codex 不支持任务目标。") from None
                goal = None
            if goal is not None and (
                expected_proposal_revision is not None
                or goal.get("status")
                not in ("paused", "blocked", "usageLimited", "budgetLimited", "complete")
            ):
                raise Conflict("请先核对并处理已有的任务目标。")
            check()
            await verify_native_idle(m, state)
            check()
            model, effort = current.model, current.effort
            notification = asyncio.get_running_loop().create_future()

            def claim():
                check()
                if before_send:
                    before_send()
                current.notification = notification

            # An empty response is only an acknowledgement. An authoritative
            # settings event can arrive either side of it on the same reader.
            try:
                await rpc.call(
                    "thread/settings/update",
                    {
                        "threadId": ident,
                        "collaborationMode": {
                            "mode": mode,
                            "settings": {
                                "model": model,
                                "reasoning_effort": effort,
                                "developer_instructions": None,
                            },
                        },
                    },
                    before_send=claim,
                )
                revision = (
                    await asyncio.wait_for(notification, MODE_NOTIFICATION_SECONDS) if connected() else None
                )
                if (
                    not connected()
                    or not revision
                    or revision != current.verified_revision(state)
                    or current.mode != mode
                    or (current.model, current.effort) != (model, effort)
                ):
                    raise UncertainOperation("模式切换结果待核对。")
                if mode == "default":
                    current.switched_from = expected_revision
                return revision
            except (TimeoutError, ConnectionError) as exc:
                if current.notification is None or isinstance(exc, UncertainOperation):
                    raise
                raise UncertainOperation("模式切换结果待核对。") from exc
            finally:
                if current.notification is notification:
                    current.notification = None
                    # A lost reply or an unrelated event cannot authorize a
                    # second write based on the original revision.
                    if current.revision == expected_revision:
                        current.invalidate()
                        m.changed()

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

    def identity_probe(self):
        # Preserve request order even when a probe must wait for a slot.
        self._identity_request += 1
        return self._identity_request

    def bind_account(self, epoch, identity, sequence):
        bound = self._verified_account
        if bound and bound[0] == epoch:
            if sequence < bound[2]:
                if bound[1] != identity:
                    raise Conflict("账户或连接已变化。")
                return
            # Explicit sign-out or API key mode also ends a verified account.
            # An inconclusive probe cannot authorize a write or prove a change.
            if identity is not None and bound[1] != identity:
                self.manager.invalidate_account(epoch)
                raise NativeAccountChanged("原生账号已变化，请重新连接。")
        if isinstance(identity, tuple):
            self._verified_account = (epoch, identity, sequence)

    def latest_identity(self) -> NativeIdentity | None:
        """Only for invalidating earlier evidence, never for authorizing a new read."""
        latest = self._latest_identity
        return latest[2] if latest and latest[1] == self.manager.epoch else None

    async def probe_identity(self, epoch, probe, *, fresh, rpc=None):
        """A recovery check may use its own RPC before the manager is online."""
        identity = None
        try:
            if rpc is None:
                rpc = self.manager.ensure_connected()
            identity = await self.read_identity(rpc, fresh=fresh, allow_accountless=True)
            return identity
        finally:
            # An inconclusive probe invalidates older diagnoses without
            # retiring the connection or changing the pinned account.
            if not self._latest_identity or probe > self._latest_identity[0]:
                self._latest_identity = (probe, epoch, identity)

    async def account_identity(self, *, fresh=False, allow_accountless=False):
        # Never reuse a prior probe for write admission or receipt disclosure.
        # Regular readers may use the per-connection cache as before.
        key = "operation-account-identity" if allow_accountless else "private-account-identity"
        epoch = self.manager.epoch
        probe = self.identity_probe()
        async with self._identity_slots if fresh else self._identity_lock:
            if epoch != self.manager.epoch:
                raise Conflict("账户或连接已变化。")
            started = monotonic()
            hit = self.cache.get(key)
            if not fresh and hit and hit[0] == epoch and started - hit[1] < 30:
                return hit[2]
            identity = await self.probe_identity(epoch, probe, fresh=fresh)
            if epoch != self.manager.epoch:
                raise Conflict("账户或连接已变化。")
            # Reject stale results before they can retire a newer account.
            latest = self.cache.get(key)
            if latest and latest[0] == epoch and latest[1] > started:
                if fresh and latest[2] != identity:
                    raise Conflict("账户或连接已变化。")
                return latest[2]
            self.bind_account(epoch, identity, probe)
            # Check account transitions before hiding connection-only identities
            # from preference readers and their private cache.
            if not allow_accountless and isinstance(identity, str):
                identity = None
            # A fresh operation may establish the first account before the
            # private reader's cached negative result expires.
            if allow_accountless and isinstance(identity, tuple):
                private = self.cache.get("private-account-identity")
                if private and private[0] == epoch and private[1] <= started and not private[2]:
                    self.cache.pop("private-account-identity")
            self.cache[key] = (epoch, started, identity)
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
