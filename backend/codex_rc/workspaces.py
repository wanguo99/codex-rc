"""Explicit workspace catalog and read-only parent/child inspection."""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path, PurePosixPath, PureWindowsPath
from collections.abc import Awaitable, Callable

from .sessions import SessionManager, ThreadState, Conflict, UncertainOperation
from .lifecycle import DESCENDANT_SOURCES


def windows_workspace(cwd):
    """A drive-qualified directory candidate; the daemon still verifies its exact identity."""
    if not isinstance(cwd, str) or not re.fullmatch(r"[A-Za-z]:[\\/].+", cwd):
        return False
    parts = re.split(r"[\\/]", cwd[3:])
    path = PureWindowsPath(cwd)
    return path.is_absolute() and all(
        part and not part.endswith((".", " ")) and not re.search(r'[\x00-\x1f:<>"|?*]', part)
        for part in parts
    )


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

    async def start(self, workspace_id: str, *, before_send: Callable[[], None] | None = None) -> str:
        m = self.manager
        async with m.scan_lock:
            selected = next(
                (item for item in (await self.catalog())["items"] if item["id"] == workspace_id), None
            )
            if not selected:
                raise Conflict("请选择已授权、可用的工作目录。")
            return await self._start_blank(selected["cwd"], before_send=before_send)

    async def _verify_catalog_path(self, rpc, cwd, authorize):
        m = self.manager
        params = m.saved_params()
        params.update(cwd=cwd, useStateDbOnly=True, limit=100)
        result = await rpc.call("thread/list", params)
        in_catalog = any(
            m.eligible(meta) and not meta.get("ephemeral") and meta.get("cwd") == cwd
            for meta in result.get("data", [])
        )
        if not in_catalog:
            # A verified blank thread can exist before its first saved turn.
            fresh = next(
                (
                    ident
                    for ident in m.created_here
                    if m.current_created(ident) and m.states[ident].metadata.get("cwd") == cwd
                ),
                None,
            )
            if fresh:
                authorize()
                meta = (await rpc.call("thread/read", {"threadId": fresh, "includeTurns": False})).get(
                    "thread", {}
                )
                in_catalog = (
                    m.current_created(fresh)
                    and meta.get("id") == fresh
                    and m.eligible(meta)
                    and not meta.get("ephemeral")
                    and meta.get("cwd") == cwd
                    and meta.get("status", {}).get("type") in {"idle", "active"}
                )
        if not in_catalog:
            raise Conflict("工作目录不在当前账号的会话目录中。")

    async def start_remote(
        self,
        cwd: str,
        *,
        before_send: Callable[[], None],
        authorize: Callable[[], None],
        windows=False,
        verify_directory: Callable[[str], Awaitable[None]] | None = None,
    ) -> str:
        """Create only in a current-account directory, verified on that runtime."""
        m = self.manager
        if windows:
            allowed_path = windows_workspace(cwd)
        else:
            path = PurePosixPath(cwd)
            allowed_path = (
                path.is_absolute()
                and path != path.parent
                and path.as_posix() == cwd
                and ".." not in path.parts
                and "\x00" not in cwd
            )
        if m.allowlist or not m.synchronized or not allowed_path:
            raise Conflict("请选择已授权、可用的工作目录。")
        # Opening SFTP on a slow device must not block the session scanner.
        if verify_directory is not None:
            authorize()
            await verify_directory(cwd)
        async with m.scan_lock:
            authorize()
            rpc, epoch = m.ensure_connected(), m.epoch
            if verify_directory is None:
                await self._verify_catalog_path(rpc, cwd, authorize)
            if m.epoch != epoch or not m.synchronized:
                raise Conflict("账户或连接已变化，请重新选择工作目录。")
            # Never probe an arbitrary client-supplied path. Refuse symlinks and
            # unavailable metadata rather than falling back to local filesystem access.
            authorize()
            info = await rpc.call("fs/getMetadata", {"path": cwd})
            if (
                info.get("isDirectory") is not True
                or info.get("isFile") is not False
                or info.get("isSymlink") is not False
            ):
                raise Conflict("远端工作目录不可用或无法核验。")
            if m.epoch != epoch or not m.synchronized:
                raise Conflict("账户或连接已变化，请重新选择工作目录。")
            return await self._start_blank(cwd, before_send=before_send)

    async def _start_blank(self, cwd: str, *, before_send: Callable[[], None] | None = None) -> str:
        m = self.manager
        rpc, epoch = m.ensure_connected(), m.epoch

        def claim():
            if m.epoch != epoch or m.rpc is not rpc or not m.synchronized:
                raise Conflict("账户或连接已变化。")
            if before_send:
                before_send()

        result = await rpc.call(
            "thread/start", {"cwd": cwd}, **({"before_send": claim} if before_send else {})
        )
        if epoch != m.epoch:
            raise UncertainOperation("创建会话结果未知，请刷新列表。")
        meta = result.get("thread") or {}
        ident = meta.get("id")
        if (
            not isinstance(ident, str)
            or not ident
            or ident in m.states
            or ident in m.verified
            or not m.eligible(meta)
            or meta.get("ephemeral")
            or meta.get("cwd") != cwd
        ):
            raise UncertainOperation("创建结果尚不能核对，请刷新列表。")
        s = ThreadState(ident, meta, attached=True, initial_created_at=time.time())
        s.settings.update(
            {
                k: result[k]
                for k in ("model", "modelProvider", "serviceTier", "activePermissionProfile")
                if k in result
            }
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
