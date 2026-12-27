"""One request-local check after an explicit create-and-start, never a replay queue."""

from __future__ import annotations

import asyncio
from uuid import uuid4

from ..collaboration import require_mode, verify_native_idle
from ..domain import Conflict
from ..rpc import RpcError
from ..session_scan import page_data
from ..workspaces import Workspaces
from .operation_journal import OperationRefused

START_DELAY = 2.0
START_MESSAGE = (
    "请按刚确认的任务目标开始实施，先核对当前进度，避免重复执行。"
    "如有阶段计划且可用，请用 update_plan 跟踪进度，每完成一个阶段更新一次。"
    "没有该工具时请继续实施，在对话里汇报进度。"
)


class GoalStart:
    """Only the request that actually dispatched goal/set can start a second operation.

    A native turn can start AND finish before the goal response. Never interpret
    a later idle reading alone as evidence that the goal has not started.
    """

    state = None
    goal = None
    sent = False

    def arm(self, entry, thread, scope, version):
        state = entry.manager.require(thread)
        mode = state.collaboration.mode
        require_mode(state, mode, state.collaboration.verified_revision(state))
        if mode == "plan" or self.state is not None:
            raise Conflict("会话暂时无法开始。")
        self.state = state
        self.entry = entry
        self.scope = scope
        self.version = version
        self.mode = mode
        self.settings = state.collaboration.settings_seq
        self.activity = state.collaboration.activity_seq
        self.model = state.collaboration.model
        self.effort = state.collaboration.effort
        self.starts = state.turn_start_seq
        self.goals = state.goal_seq
        self.tail = next(reversed(state.turns), None)

    def started(self):
        return self.state.turn_start_seq != self.starts

    def check(self, entry, scope):
        state = self.state
        if (
            self.sent
            or entry is not self.entry
            or scope != self.scope
            or entry.manager.require(state.id) is not state
            or not entry.manager.synchronized
            or self.started()
            or state.collaboration.settings_seq != self.settings
            or state.collaboration.activity_seq - self.activity != state.goal_seq - self.goals
            or state.collaboration.model != self.model
            or state.collaboration.effort != self.effort
            or next(reversed(state.turns), None) != self.tail
            or state.goal_seq != self.checked_seq
            or state.goal_seq > self.goals + 1
        ):
            raise Conflict("会话或目标已变化。")
        require_mode(state, self.mode, self.revision)

    async def verify(self, entry, scope, files, authorize):
        """Run under the ordinary message lock, just before the start write."""

        def guard():
            authorize()
            self.check(entry, scope)

        guard()
        if not self.state.lock.locked():
            raise Conflict("无法核对会话输入。")
        if files:
            await files.read(self.goal["objective"], before_send=guard)
            guard()
        # Metadata only. A completed turn may have arrived while the event
        # channel was unavailable, even though the thread is idle again.
        page = await entry.rpc.call(
            "thread/turns/list",
            {
                "threadId": self.state.id,
                "limit": 1,
                "itemsView": "notLoaded",
                "sortDirection": "desc",
            },
        )
        guard()
        rows, cursor = page_data(page)
        if (not rows and (self.tail is not None or cursor)) or (
            rows
            and (
                len(rows) != 1
                or not isinstance(rows[0], dict)
                or not self.tail
                or rows[0].get("id") != self.tail
                or rows[0].get("status") not in ("completed", "failed", "interrupted")
            )
        ):
            raise Conflict("无法确认上一轮执行状态。")
        queue, cursor = page_data(
            await entry.rpc.call(
                "thread/queue/list", {"threadId": self.state.id, "limit": 1}, before_send=guard
            )
        )
        guard()
        if queue or cursor:
            raise Conflict("会话仍有排队中的输入。")
        # Ordinary messages may recover a system error. An automatic first
        # turn requires a positively idle thread and the same active goal.
        await verify_native_idle(entry.manager, self.state)
        guard()
        await Workspaces(entry.manager).verify_goal(self.state.id, self.goal)
        guard()

    async def finish(self, executor, owner, target, thread, request, message_type, limit):
        if self.started():
            return "observed"
        if not self.goal or type(self.goal.get("updatedAt")) is not int or len(START_MESSAGE) > limit:
            return "skipped"
        self.attachment = request.useAttachment
        # Do not hold the thread lock or the goal receipt open while waiting.
        await asyncio.sleep(START_DELAY)
        if self.started():
            return "observed"
        self.checked_seq = self.state.goal_seq
        self.revision = self.state.collaboration.verified_revision(self.state)
        message = message_type(
            connectionEpoch=request.connectionEpoch,
            operationId=uuid4(),
            expectedTurnId=None,
            inputVersion=self.version,
            text=START_MESSAGE,
        )
        try:
            self.check(self.entry, self.scope)
            receipt = await executor.execute(owner, target, thread, "message", message, launch=self)
        except (
            Conflict,
            OperationRefused,
            KeyError,
            PermissionError,
            ConnectionError,
            TimeoutError,
            RpcError,
        ):
            if self.sent:
                return "unknown"
            return "observed" if self.started() else "skipped"
        if receipt["state"] == "confirmed":
            return "sent"
        if self.sent:
            return "unknown"
        return "observed" if self.started() else "skipped"
