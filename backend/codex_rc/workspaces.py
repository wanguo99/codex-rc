"""Explicit workspace catalog and read-only parent/child inspection."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .sessions import SessionManager, ThreadState, Conflict, UncertainOperation
from .lifecycle import DESCENDANT_SOURCES


class Workspaces:
    def __init__(self, manager: SessionManager, configured: tuple[Path, ...] = ()):
        self.manager, self.configured = manager, configured

    async def catalog(self) -> dict:
        m = self.manager
        if m.allowlist:
            return {"items": [], "complete": True}
        if not m.synchronized:
            raise Conflict("后台尚未完成同步，请稍后刷新工作目录。")
        rpc, epoch = m.ensure_connected(), m.epoch
        result = {}

        def add(cwd):
            if not isinstance(cwd, (str, Path)):
                return
            path = Path(cwd)
            if not path.is_absolute():
                return
            try:
                resolved = path.resolve(strict=True)
                if not resolved.is_dir() or resolved.parent == resolved:
                    return
            except (OSError, RuntimeError, ValueError):
                return
            key = hashlib.sha256(str(resolved).encode()).hexdigest()[:32]
            result[key] = {"id": key, "name": resolved.name, "cwd": str(resolved)}

        complete = True
        if self.configured:
            # Configured roots are an explicit allowlist, not an additive grant.
            for path in self.configured:
                add(path)
        else:
            for state in list(m.states.values()):
                if (
                    state.id in m.verified
                    and m.eligible(state.metadata)
                    and not state.metadata.get("ephemeral")
                ):
                    add(state.metadata.get("cwd"))
            # Read the same current-account, non-archived metadata index as the
            # conversation catalog, including unloaded sessions. No thread resume.
            cursor, seen = None, set()
            for _ in range(20):
                params = m.saved_params(cursor)
                params.update(sortKey="recency_at", useStateDbOnly=True, limit=100)
                page = await rpc.call("thread/list", params)
                if epoch != m.epoch or not m.synchronized:
                    raise Conflict("账户或连接已变化，请重新选择工作目录。")
                for meta in page.get("data", []):
                    if m.eligible(meta) and not meta.get("ephemeral"):
                        add(meta.get("cwd"))
                cursor = page.get("nextCursor")
                if not cursor:
                    break
                if cursor in seen:
                    raise Conflict("工作目录分页异常。")
                seen.add(cursor)
            else:
                complete = False
        if epoch != m.epoch or not m.synchronized:
            raise Conflict("账户或连接已变化，请重新选择工作目录。")
        items = sorted(result.values(), key=lambda item: (item["name"].casefold(), item["cwd"]))
        return {"items": items[:500], "complete": complete and len(items) <= 500}

    async def start(self, workspace_id: str) -> str:
        m = self.manager
        async with m.scan_lock:
            selected = next(
                (item for item in (await self.catalog())["items"] if item["id"] == workspace_id), None
            )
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
            m.catalog_changed()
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
