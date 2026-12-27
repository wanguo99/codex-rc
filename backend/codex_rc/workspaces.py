"""Workspace catalog, read-only child inspection and explicit goal changes."""

from __future__ import annotations

import re
import time
from pathlib import PurePosixPath, PureWindowsPath
from collections.abc import Awaitable, Callable

from .collaboration import require_mode, verify_native_idle
from .goal_files import DIRECT_LIMIT, GoalFileError, is_reference
from .goal_idle import IdleGoalEdit
from .goal_usage import GoalUsage, goal_revision
from .session_scan import catalog_page, spawn_parent
from .sessions import ReadScope, SessionManager, ThreadState, Conflict, UncertainOperation
from .lifecycle import DESCENDANT_SOURCES


class GoalChanged(Conflict):
    """A same-thread native update invalidated an in-flight goal read."""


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
    def __init__(self, manager: SessionManager):
        self.manager = manager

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

    async def _start_blank(self, cwd: str, *, before_send: Callable[[], None]) -> str:
        m = self.manager
        rpc, epoch = m.ensure_connected(), m.epoch

        def claim():
            if m.epoch != epoch or m.rpc is not rpc or not m.synchronized:
                raise Conflict("账户或连接已变化。")
            before_send()

        result = await rpc.call("thread/start", {"cwd": cwd}, before_send=claim)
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
        s.collaboration.created(result)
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
        rows, cursor = catalog_page(result)
        if len(rows) > 100 or len({row["id"] for row in rows}) != len(rows):
            raise Conflict("无法核对子智能体目录。")
        # A descendant listing can include forks. Require an unbroken, authorized
        # native spawn lineage before granting even a read-only transcript.
        parents = {t["id"]: spawn_parent(t, include_saved=True) for t in rows if m.allowed(t["id"])}

        def visible(child):
            seen = set()
            while child and child in parents and child not in seen:
                seen.add(child)
                child = parents[child]
                if child == ident:
                    return True
            return False

        return {
            "items": [
                {
                    "id": t["id"],
                    "parentId": parents[t["id"]],
                    "title": str(t.get("agentNickname") or t.get("name") or "子会话")[:120],
                    "role": t.get("agentRole"),
                    "status": (t.get("status") or {}).get("type"),
                }
                for t in rows
                if t["id"] != ident and visible(t["id"])
            ],
            "more": bool(cursor),
        }

    async def child_transcript(self, ident: str, child: str, cursor: str | None):
        m = self.manager
        scope = await m.read_scope(ident)
        if not scope.live or not scope.state.attached or not m.allowed(child):
            raise KeyError(child)
        removed = m.removed_at.get(child, 0)
        children = await self.children(ident)
        m.validate_read(scope)
        if not any(t["id"] == child for t in children["items"]):
            raise KeyError(child)
        # Never register a child as an ordinary workspace or enable writes.
        child_scope = ReadScope(ThreadState(child, {"id": child}), scope.epoch, removed, False)
        page = await m.history.read_transcript(child_scope, cursor)
        m.validate_read(scope)
        m.validate_read(child_scope)
        return page

    async def goal(self, ident: str, *, include_proposal: bool = False):
        m = self.manager
        s = m.require(ident)
        rpc = m.ensure_connected()
        epoch = m.epoch
        observed = s.goal_seq
        result = await rpc.call("thread/goal/get", {"threadId": ident})
        if epoch != m.epoch or m.states.get(ident) is not s:
            raise Conflict("会话已变化。")
        if observed != s.goal_seq:
            raise GoalChanged("任务目标已变化，请刷新核对。")
        if not isinstance(result, dict) or "goal" not in result:
            raise Conflict("无法核对任务目标。")
        goal = result["goal"]
        if goal is None:
            s.goal_usage = None
            s.proposals.bind_goal(None, None)
            return {"goal": None}
        if not isinstance(goal, dict) or not isinstance(goal.get("objective"), str):
            raise Conflict("无法核对任务目标。")
        if goal.get("threadId") != ident:
            raise Conflict("目标会话不匹配。")
        # A goal update can arrive before the read model catches up. Only
        # counters may come from the notice. Keep all write guards from /get.
        notice = s.goal_usage
        if notice and notice.advances(GoalUsage.read(ident, goal)):
            goal = {**goal, "tokensUsed": notice.tokens, "timeUsedSeconds": notice.seconds}
        else:
            s.goal_usage = None
        objective = goal["objective"]
        oversized = len(objective) > DIRECT_LIMIT
        # Detect a malformed native reference before clipping could remove its suffix.
        hidden = oversized and is_reference(objective)
        updated = None if oversized else goal.get("updatedAt")
        return {
            **({"adoptedProposal": s.proposals.for_goal(goal)} if include_proposal else {}),
            "goal": {
                k: goal[k] for k in ("status", "tokenBudget", "tokensUsed", "timeUsedSeconds") if k in goal
            }
            | {
                "objective": "" if hidden else objective[:DIRECT_LIMIT],
                **({"attachment": "unavailable"} if hidden else {}),
                "updatedAt": updated,
                "revision": goal_revision(goal) if updated is not None else None,
            },
        }

    async def verify_goal(self, ident: str, expected: dict | None):
        """Revalidate the native value after file I/O even if a notice was missed."""
        current = (await self.goal(ident))["goal"]
        if (expected is None) != (current is None) or (
            current and any(current[k] != expected[k] for k in ("updatedAt", "revision", "objective"))
        ):
            raise GoalChanged("任务目标已变化，请刷新核对。")
        # Usage can advance within the same native timestamp and revision.
        return current

    async def change_goal(
        self,
        ident: str,
        action: str,
        expected: int | None,
        objective: str | None,
        *,
        expected_revision: str | None = None,
        expected_mode_revision: str | None = None,
        expected_proposal_revision: str | None = None,
        expected_switch_revision: str | None = None,
        attachments,
        attachment_operation: str | None,
        before_file,
        before_send,
        creation_mode: str | None = None,
        replace_if_idle: bool | None = None,
    ):
        m = self.manager
        state = m.require(ident)
        async with state.lock:
            rpc = m.ensure_connected()
            epoch = m.epoch
            goal_seq = state.goal_seq
            from_plan = any(
                revision is not None
                for revision in (expected_mode_revision, expected_proposal_revision, expected_switch_revision)
            )
            proposal = state.proposals.proposal if from_plan else None
            if replace_if_idle is not None and (
                replace_if_idle is not True
                or action != "edit"
                or not expected_revision
                or type(expected) is not int
                or not objective
                or creation_mode is not None
            ):
                raise Conflict("重新制定目标须核对原目标版本。")
            replacement = IdleGoalEdit(m, state) if replace_if_idle else None

            def check():
                if (
                    m.epoch != epoch
                    or m.rpc is not rpc
                    or m.require(ident) is not state
                    or not state.attached
                    or state.metadata.get("status", {}).get("type") == "notLoaded"
                ):
                    raise Conflict("任务目标所属会话已变化。")
                if action in ("create", "resume") and state.collaboration.mode == "plan":
                    raise Conflict("请先退出 Plan 模式，再激活任务目标。")
                if replacement:
                    replacement.check()
                if from_plan:
                    if (
                        action != "create"
                        or not expected_mode_revision
                        or not proposal
                        or not expected_proposal_revision
                        or state.proposals.revision != expected_proposal_revision
                        or (
                            expected_switch_revision is not None
                            and state.collaboration.switched_from != expected_switch_revision
                        )
                    ):
                        raise Conflict("方案或会话模式已变化，请重新核对。")
                    require_mode(state, "default", expected_mode_revision)
                if state.goal_seq != goal_seq:
                    raise Conflict("任务目标已变化，请刷新。")

            async def verify_thread():
                check()
                if replacement:
                    await replacement.verify(check)
                elif from_plan or creation_mode == "start":
                    await verify_native_idle(m, state)
                    check()

            await verify_thread()
            current = (await self.goal(ident))["goal"]
            check()
            if replacement and (
                not current
                or current.get("status") != "active"
                or type(current.get("updatedAt")) is not int
                or not current["objective"].strip()
            ):
                raise Conflict("只能重新制定已激活的目标。")
            attached_goal = current is not None and is_reference(current["objective"])
            if (
                (current is None) != (action == "create")
                or (current and (expected is None or current.get("updatedAt") != expected))
                # Native timestamps have second precision. An old client must
                # never mutate a file-backed goal using the timestamp alone.
                or (current and (attached_goal or attachment_operation) and not expected_revision)
                or (
                    expected_revision is not None
                    and (not current or current["revision"] != expected_revision)
                )
            ):
                raise Conflict("任务目标已变化，请刷新。")

            def guard_file():
                check()
                before_file()

            verify_file = attached_goal and action in {"edit", "resume"}
            if verify_file or attachment_operation:
                try:
                    if verify_file:
                        await attachments.read(current["objective"], before_send=guard_file)
                    if attachment_operation:
                        objective = await attachments.save(
                            attachment_operation, objective, before_send=guard_file
                        )
                except GoalFileError:
                    raise Conflict("无法核验任务目标附件。") from None
                # File operations span several round trips. Recheck even when
                # a second client changed the goal without a notification.
                await verify_thread()
                await self.verify_goal(ident, current)
                check()
            params = {"threadId": ident, "origin": "user"}
            if action in {"create", "edit"}:
                params["objective"] = objective
                if action == "create" and creation_mode:
                    params["status"] = "paused" if creation_mode == "paused" else "active"
            elif action in {"pause", "resume"}:
                if current.get("status") != ("active" if action == "pause" else "paused"):
                    raise Conflict("任务目标状态已变化。")
                params["status"] = "paused" if action == "pause" else "active"
            elif action != "clear":
                raise Conflict("不支持的目标操作。")

            def guard():
                check()
                before_send()

            result = await rpc.call(
                "thread/goal/clear" if action == "clear" else "thread/goal/set", params, before_send=guard
            )
            goal = result.get("goal") if isinstance(result, dict) else None
            if action == "clear":
                confirmed = isinstance(result, dict) and result.get("cleared") is True
            else:
                confirmed = isinstance(goal, dict) and goal.get("threadId") == ident
                if confirmed and (
                    replacement
                    or creation_mode
                    or from_plan
                    or attachment_operation
                    or (attached_goal and action == "edit")
                ):
                    # A settings or goal notification can precede the response.
                    # A subsequent clear/edit must not resurrect this proposal.
                    confirmed = goal.get("objective") == objective and (
                        state.goal_seq == goal_seq or state.proposals.matches_notice(goal)
                    )
                if confirmed and creation_mode == "paused":
                    confirmed = goal.get("status") == "paused"
            if not confirmed:
                raise UncertainOperation("目标操作结果待核对。")
            if action in ("clear", "edit", "create"):
                if state.goal_seq == goal_seq or action == "clear":
                    state.goal_usage = None
                state.proposals.bind_goal(proposal, goal)
            m.changed()
            if creation_mode == "start" and goal.get("status") == "active":
                return {
                    "objective": objective,
                    "revision": goal_revision(goal),
                    "updatedAt": goal.get("updatedAt"),
                }
