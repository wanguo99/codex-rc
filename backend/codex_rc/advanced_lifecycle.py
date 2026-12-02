"""Experimental native lifecycle contract; disabled until separately validated."""

from __future__ import annotations

from .domain import Conflict, ThreadState, UncertainOperation


class AdvancedLifecycle:
    def __init__(self, manager, *, enabled=False):
        self.manager = manager
        self.enabled = enabled

    def availability(self):
        return {"fork": self.enabled, "compact": self.enabled}

    def gate(self):
        if not self.enabled:
            raise Conflict("该功能尚未完成官方真实隔离验收，当前不可用。")

    async def idle(self, ident, state, rpc, epoch):
        m = self.manager
        meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get("thread", {})
        status = meta.get("status") or {}
        if (
            epoch != m.epoch
            or m.states.get(ident) is not state
            or not state.attached
            or state.pending
            or state.pending_uncertain
            or state.active_turn
            or not m.eligible(meta)
            or meta.get("id") != ident
            or status.get("type") != "idle"
            or status.get("activeFlags")
        ):
            raise Conflict("会话必须已同步、空闲且无待交互。")
        return meta

    async def fork(self, ident, turn_id):
        self.gate()
        m = self.manager
        if m.allowlist:
            raise Conflict("受限部署不能创建未授权的新会话。")
        s = m.require(ident)
        async with s.lock:
            rpc, epoch = m.ensure_connected(), m.epoch
            source = await self.idle(ident, s, rpc, epoch)
            # Deliberately bounded: only confirmed complete turns, never a guessed anchor.
            turns = await rpc.call(
                "thread/turns/list",
                {"threadId": ident, "limit": 24, "sortDirection": "desc", "itemsView": "summary"},
            )
            if not any(
                t.get("id") == turn_id and t.get("status") == "completed" for t in turns.get("data", [])
            ):
                raise Conflict("指定轮次未确认已完成。")
            await self.idle(ident, s, rpc, epoch)
            result = await rpc.call(
                "thread/fork",
                {
                    "threadId": ident,
                    "lastTurnId": turn_id,
                    "deferGoalContinuation": True,
                    "attachToSource": False,
                },
            )
            meta = result.get("thread") or {}
            new_id = meta.get("id")
            if (
                epoch != m.epoch
                or not new_id
                or new_id == ident
                or new_id in m.states
                or not m.eligible(meta)
                or meta.get("ephemeral")
                or not source.get("cwd")
                or meta.get("cwd") != source.get("cwd")
                or (meta.get("status") or {}).get("type") != "idle"
            ):
                raise UncertainOperation("分叉返回结果尚不能核对。")
            m.states[new_id] = ThreadState(new_id, meta, attached=True)
            m.verified.add(new_id)
            m.created_here.add(new_id)
            m.changed()
            return new_id

    async def compact(self, ident):
        self.gate()
        m = self.manager
        s = m.require(ident)
        async with s.lock:
            rpc, epoch = m.ensure_connected(), m.epoch
            await self.idle(ident, s, rpc, epoch)
            await rpc.call("thread/compact/start", {"threadId": ident})
            if epoch != m.epoch or m.states.get(ident) is not s:
                raise UncertainOperation("上下文整理请求结果未知。")
            # RPC acceptance does not prove compaction completed.
            m.changed()
