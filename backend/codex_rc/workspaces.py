"""Explicit workspace catalog and read-only parent/child inspection."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .sessions import SessionManager, ThreadState, Conflict, UncertainOperation
from .lifecycle import DESCENDANT_SOURCES


class Workspaces:
    def __init__(self, manager: SessionManager, configured: tuple[Path, ...] = ()):
        self.manager, self.configured = manager, configured

    def catalog(self):
        m = self.manager
        if m.allowlist or not m.synchronized:
            return []
        # Explicit configured roots, otherwise already-authorized live work directories only.
        candidates = self.configured or tuple(
            Path(s.metadata["cwd"])
            for s in m.states.values()
            if isinstance(s.metadata.get("cwd"), str) and s.id in m.verified
        )
        result = {}
        for path in candidates:
            if not path.is_absolute():
                continue
            try:
                resolved = path.resolve(strict=True)
            except (OSError, RuntimeError):
                continue
            if not resolved.is_dir() or resolved.parent == resolved:
                continue
            key = hashlib.sha256(str(resolved).encode()).hexdigest()[:32]
            result[key] = {"id": key, "name": resolved.name, "cwd": str(resolved)}
            if len(result) >= 100:
                break
        return sorted(result.values(), key=lambda item: (item["name"], item["id"]))

    async def start(self, workspace_id: str) -> str:
        m = self.manager
        async with m.scan_lock:
            selected = next((item for item in self.catalog() if item["id"] == workspace_id), None)
            if not selected:
                raise Conflict("请选择已授权、可用的工作目录。")
            rpc, epoch = m.ensure_connected(), m.epoch
            result = await rpc.call("thread/start", {"cwd": selected["cwd"]})
            if epoch != m.epoch:
                raise UncertainOperation("创建会话结果未知，请刷新列表。")
            meta = result.get("thread") or {}
            ident = meta.get("id")
            if (
                not ident
                or not m.eligible(meta)
                or meta.get("ephemeral")
                or meta.get("cwd") != selected["cwd"]
            ):
                raise UncertainOperation("创建结果尚不能核对，请刷新列表。")
            s = ThreadState(ident, meta, attached=True)
            s.settings.update(
                {k: result[k] for k in ("model", "modelProvider", "serviceTier") if k in result}
            )
            if "reasoningEffort" in result:
                s.settings["effort"] = result["reasoningEffort"]
            m.states[ident] = s
            m.verified.add(ident)
            m.created_here.add(ident)
            m.changed()
            return ident

    async def children(self, ident: str):
        m = self.manager
        parent = m.require(ident)
        rpc = m.ensure_connected()
        epoch = m.epoch
        result = await rpc.call(
            "thread/list",
            {
                "ancestorThreadId": ident,
                "currentAccountOnly": True,
                "archived": False,
                "sourceKinds": DESCENDANT_SOURCES,
                "modelProviders": [],
                "limit": 100,
            },
        )
        if epoch != m.epoch or m.states.get(ident) is not parent:
            raise Conflict("会话已变化。")
        return {
            "items": [
                {
                    "id": t["id"],
                    "parentId": t.get("parentThreadId"),
                    "title": str(t.get("agentNickname") or t.get("name") or "子会话")[:120],
                    "role": t.get("agentRole"),
                    "status": (t.get("status") or {}).get("type"),
                }
                for t in result.get("data", [])
                if t.get("id") and m.allowed(t["id"])
            ],
            "more": bool(result.get("nextCursor")),
        }

    async def goal(self, ident: str):
        m = self.manager
        s = m.require(ident)
        rpc = m.ensure_connected()
        epoch = m.epoch
        result = await rpc.call("thread/goal/get", {"threadId": ident})
        if epoch != m.epoch or m.states.get(ident) is not s:
            raise Conflict("会话已变化。")
        goal = result.get("goal")
        if not isinstance(goal, dict):
            return {"goal": None}
        if goal.get("threadId") != ident:
            raise Conflict("目标会话不匹配。")
        return {
            "goal": {
                k: goal[k] for k in ("status", "tokenBudget", "tokensUsed", "timeUsedSeconds") if k in goal
            }
            | {"objective": str(goal.get("objective") or "")[:4000]}
        }
