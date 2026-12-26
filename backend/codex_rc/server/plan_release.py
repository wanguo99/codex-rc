"""Review and release one RC subscription without changing the native thread."""

from __future__ import annotations

import hmac
import json

from ..domain import Conflict
from ..plan_tool import read_plan_tool
from ..rpc import RpcError
from ..session_scan import InvalidNativeResponse, catalog_page, page_data, read_thread
from ..workspaces import _goal_revision
from .history_channel import TargetAppServer


class PlanRelease:
    """One short-lived inspection. Never keep the config, goal or queued input."""

    def __init__(self, manager, thread, authorize):
        self.manager = manager
        self.thread = thread
        self.authorize = authorize
        self.state = manager.require(thread)
        self.rpc = manager.ensure_connected()
        self.point = self._point()
        self.enabled = None
        self.revision = None

    def _point(self):
        s = self.state
        return (
            self.manager.removed_at.get(self.thread, 0),
            s.event_seq,
            s.goal_seq,
            s.collaboration.activity_seq,
            s.last_input_at,
            next(reversed(s.turns), None),
        )

    def _blocked(self):
        m, s = self.manager, self.state
        if (
            m.require(self.thread) is not s
            or not m.synchronized
            or self.thread not in m.verified
            or m.ensure_connected() is not self.rpc
            or not m.eligible(s.metadata)
        ):
            raise Conflict("无法核验本会话。")
        if m.plan_release_pending(self.thread):
            return "waiting"
        if s.metadata.get("ephemeral"):
            return "unsaved"
        facts = s.facts()
        if facts.blocking_attention or facts.async_pending:
            return "pending"
        if facts.active_turn or facts.status == "active":
            return "busy"
        if (
            not facts.direct_input_ready
            or facts.status != "idle"
            or s.buffer is not None
            or self._point() != self.point
        ):
            return "unavailable"
        return None

    def ensure_current(self):
        self.authorize()
        if self._blocked():
            raise Conflict("会话状态已变化，请重新核对。")

    async def inspect(self, key, config_revision):
        reason = self._blocked()
        if reason:
            return reason
        if not isinstance(self.rpc, TargetAppServer):
            return "unavailable"
        try:
            return await self._inspect(key, config_revision)
        except (InvalidNativeResponse, RpcError):
            return "unavailable"

    async def _inspect(self, key, config_revision):
        m, thread = self.manager, self.thread
        # A loaded or newly created thread may have a path but no recoverable
        # history yet. Do not use the current_created fallback here.
        self.ensure_current()
        rows, _ = catalog_page(await self.rpc.call("thread/list", m.saved_params(ident=thread)))
        if not any(row["id"] == thread and m.eligible(row) and not row.get("ephemeral") for row in rows):
            return "unsaved"
        self.ensure_current()
        meta = read_thread(
            await self.rpc.call("thread/read", {"threadId": thread, "includeTurns": False}), thread
        )
        if meta.get("ephemeral") or not isinstance(meta.get("path"), str) or not meta["path"].strip():
            return "unsaved"
        if meta["status"].get("activeFlags"):
            return "pending"
        if meta["status"]["type"] == "active":
            return "busy"
        if (
            not m.eligible(meta)
            or meta["status"]["type"] != "idle"
            or meta.get("canAcceptDirectInput") is not True
        ):
            return "unavailable"

        self.ensure_current()
        goal_result = await self.rpc.call("thread/goal/get", {"threadId": thread})
        if not isinstance(goal_result, dict) or "goal" not in goal_result:
            return "unavailable"
        goal = goal_result["goal"]
        goal_stamp = None
        if goal is not None:
            if not isinstance(goal, dict) or goal.get("threadId") != thread:
                return "unavailable"
            if goal.get("status") in ("active", "blocked", "usageLimited", "budgetLimited"):
                return "goal"
            if (
                goal.get("status") not in ("paused", "complete")
                or not isinstance(goal.get("objective"), str)
                or type(goal.get("updatedAt")) is not int
            ):
                return "unavailable"
            goal_stamp = (goal["updatedAt"], _goal_revision(goal))

        self.ensure_current()
        queue, cursor = page_data(
            await self.rpc.call(
                "thread/queue/list", {"threadId": thread, "limit": 1}, before_send=self.ensure_current
            )
        )
        if queue or cursor:
            return "pending"
        config = await read_plan_tool(self.rpc, before_send=self.ensure_current)
        self.ensure_current()
        version = config_revision(config)
        if not version or config.enabled is None or config.effective is not config.enabled:
            return "unavailable"
        self.enabled = config.enabled
        # The settings version is already scoped to owner, device, target,
        # native identity and epoch. Bind it to this thread and idle boundary.
        fields = [
            "plan-release:v1",
            version,
            thread,
            self.point,
            meta["path"],
            meta.get("updatedAt"),
            goal_stamp,
        ]
        self.revision = hmac.digest(key, json.dumps(fields, separators=(",", ":")).encode(), "sha256").hex()
        return "ready"

    async def release(self, expected, before_send):
        if not self.revision or not hmac.compare_digest(expected, self.revision):
            raise Conflict("计划工具设置或原会话已变化。")

        def claim():
            self.ensure_current()
            before_send()
            self.manager.begin_plan_release(self.state)

        try:
            result = await self.rpc.call("thread/unsubscribe", {"threadId": self.thread}, before_send=claim)
        except RpcError as exc:
            if exc.code in (-32601, -32602):
                self.manager.cancel_plan_release(self.state)
            raise
        # Never infer unloading from a successful unsubscribe. Another client
        # can hold the thread. A verified scan or native close ends the wait.
        self.manager.scan_wakeup.set()
        if not isinstance(result, dict) or result.get("status") not in (
            "unsubscribed",
            "notSubscribed",
            "notLoaded",
        ):
            raise Conflict("无法确认订阅状态。")
