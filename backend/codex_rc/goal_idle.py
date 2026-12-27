"""Read-only checks shared by goal startup and idle-only objective replacement."""

from __future__ import annotations

from .collaboration import read_idle_thread, require_idle
from .domain import Conflict, ThreadState
from .session_scan import page_data, valid_id


async def completed_tail(rpc, thread: str) -> str | None:
    """Only inspect the latest turn's metadata, never its messages or output."""
    rows, cursor = page_data(
        await rpc.call(
            "thread/turns/list",
            {"threadId": thread, "limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"},
        )
    )
    if not rows and not cursor:
        return None
    if (
        len(rows) != 1
        or not isinstance(rows[0], dict)
        or not valid_id(rows[0].get("id"))
        or rows[0].get("status") not in ("completed", "failed", "interrupted")
    ):
        raise Conflict("无法确认上一轮执行状态。")
    return rows[0]["id"]


async def require_empty_queue(rpc, thread: str, guard) -> None:
    queue, cursor = page_data(
        await rpc.call("thread/queue/list", {"threadId": thread, "limit": 1}, before_send=guard)
    )
    guard()
    if queue or cursor:
        raise Conflict("会话仍有排队中的输入。")


class IdleGoalEdit:
    """One locked edit. An intervening event invalidates the original idle check."""

    def __init__(self, manager, state: ThreadState):
        self.manager = manager
        self.state = state
        self.point = self._point()
        self.tail = next(reversed(state.turns), None)
        self.checked = False

    def _point(self):
        state = self.state
        # event_seq includes thread/queue/changed, even with no local queue projection.
        return state.event_seq, state.turn_start_seq, state.collaboration.settings_seq, state.last_input_at

    def check(self):
        m, s = self.manager, self.state
        require_idle(s)
        if (
            not m.connected
            or not m.synchronized
            or not m.eligible(s.metadata)
            or s.metadata.get("ephemeral")
            or s.collaboration.mode == "plan"
            or self._point() != self.point
        ):
            raise Conflict("请退出 Plan 模式，核对会话空闲后再重新制定目标。")

    async def verify(self, guard):
        m, s = self.manager, self.state
        guard()
        rpc = m.ensure_connected()
        tail = await completed_tail(rpc, s.id)
        guard()
        if (self.checked or self.tail is not None) and tail != self.tail:
            raise Conflict("会话轮次已变化，请刷新核对。")
        self.tail, self.checked = tail, True
        await require_empty_queue(rpc, s.id, guard)
        latest = await read_idle_thread(m, s)
        guard()
        # An objective edit does not write collaboration settings. Legacy
        # threads may lack a mode revision, but never override an observed Plan.
        mode = latest.get("collaborationMode")
        if mode is not None and (not isinstance(mode, dict) or mode.get("mode") != "default"):
            raise Conflict("请退出 Plan 模式后再重新制定目标。")
