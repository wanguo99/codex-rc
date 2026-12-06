"""Official, user-initiated thread lifecycle operations only."""

from __future__ import annotations

from contextlib import asynccontextmanager
from collections.abc import Callable

from .sessions import SessionManager, Conflict, UncertainOperation, SAVED_SOURCES

DESCENDANT_SOURCES = SAVED_SOURCES + [
    "subAgent",
    "subAgentReview",
    "subAgentCompact",
    "subAgentThreadSpawn",
    "subAgentOther",
]


class DeleteBlocked(Conflict):
    """A bounded, account-scoped preflight or native refusal, never a delete attempt."""

    MESSAGES = {
        "active_references": "该会话仍在其他地方使用，暂不能删除。",
        "occupied_elsewhere": "该会话或其关联会话正被其他地方使用，暂不能删除。",
        "attached_dependency": "该会话仍有其他关联会话使用，暂不能删除。",
        "fork_dependency": "该会话历史仍被其他分支会话使用，暂不能删除。",
        "unverifiable": "无法完整核对会话占用状态，暂不能删除。",
    }

    def __init__(self, reason: str, reference_count: int | None = None):
        self.reason = reason
        self.reference_count = reference_count
        message = self.MESSAGES[reason]
        if reference_count is not None:
            message += f" 已核验活跃引用：{reference_count}。"
        super().__init__(message)

    def view(self):
        return {"reason": self.reason, "activeReferenceCount": self.reference_count}


def is_busy(state, status):
    return bool(
        status.get("type") == "active"
        or status.get("activeFlags")
        or (state and (state.pending or state.async_pending or state.pending_uncertain or state.active_turn))
    )


@asynccontextmanager
async def thread_lock(state):
    if state is None:
        yield
    else:
        async with state.lock:
            yield


class Lifecycle:
    def __init__(self, manager: SessionManager):
        self.manager = manager

    async def find(self, ident: str, archived: bool) -> dict:
        m = self.manager
        if not m.allowed(ident):
            raise KeyError(ident)
        rpc, epoch = m.ensure_connected(), m.epoch
        params = m.saved_params(ident=ident)
        params["archived"] = archived
        result = await rpc.call("thread/list", params)
        if m.epoch != epoch:
            raise Conflict("账户或连接已变化。")
        for item in result.get("data", []):
            if item.get("id") == ident and m.eligible(item) and not item.get("ephemeral"):
                return item
        if not archived and m.current_created(ident):
            meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get(
                "thread", {}
            )
            if (
                epoch == m.epoch
                and m.current_created(ident)
                and meta.get("id") == ident
                and m.eligible(meta)
                and not meta.get("ephemeral")
                and meta.get("status", {}).get("type") in {"idle", "active"}
            ):
                return meta
        raise KeyError(ident)

    async def safe_to_remove(self, ident: str, archived: bool, rpc, *, refs=None) -> set[str]:
        m = self.manager
        state = m.states.get(ident)
        if is_busy(state, {}):
            if refs is None:
                raise Conflict("正在执行或等待交互的会话不可移除。")
            refs.add(ident)
        meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get("thread", {})
        status = meta.get("status") or {}
        if meta.get("id") != ident or status.get("type") not in {"idle", "notLoaded", "active"}:
            if refs is not None:
                raise DeleteBlocked("unverifiable")
            raise Conflict("会话状态未知或仍在运行，无法移除。")
        if is_busy(state, status):
            if refs is None:
                raise Conflict("会话状态未知或仍在运行，无法移除。")
            refs.add(ident)
        # Current-account persisted descendants can be active even if the
        # parent is idle. Count each verified ID only once across all sources.
        descendants = set()
        for archived_children in (False, True):
            cursor = None
            seen = set()
            while True:
                result = await rpc.call(
                    "thread/list",
                    {
                        "ancestorThreadId": ident,
                        "archived": archived_children,
                        "currentAccountOnly": True,
                        "sourceKinds": DESCENDANT_SOURCES,
                        "modelProviders": [],
                        "limit": 100,
                        "cursor": cursor,
                    },
                )
                for child in result.get("data", []):
                    child_id = child.get("id")
                    child_status = child.get("status") or {}
                    if (
                        not isinstance(child_id, str)
                        or not child_id
                        or child_id == ident
                        or not m.allowed(child_id)
                        or child_status.get("type") not in {"idle", "notLoaded", "active"}
                    ):
                        if refs is not None:
                            raise DeleteBlocked("unverifiable")
                        raise Conflict("派生会话仍在执行、状态未知或超出授权范围。")
                    descendants.add(child_id)
                    if is_busy(m.states.get(child_id), child_status):
                        if refs is None:
                            raise Conflict("派生会话仍在执行、状态未知或超出授权范围。")
                        refs.add(child_id)
                cursor = result.get("nextCursor")
                if not cursor:
                    break
                if cursor in seen or len(seen) >= 10:
                    if refs is not None:
                        raise DeleteBlocked("unverifiable")
                    raise Conflict("派生会话列表不完整，无法安全移除。")
                seen.add(cursor)
        return descendants

    async def attached_dependencies(self, ident: str, rpc, refs) -> set[str]:
        """The native list filter includes hidden attached side chats, even empty ones."""
        m = self.manager
        attached = set()
        for archived in (False, True):
            cursor, seen = None, set()
            while True:
                result = await rpc.call(
                    "thread/list",
                    {
                        "attachedToThreadId": ident,
                        "archived": archived,
                        "currentAccountOnly": True,
                        "sourceKinds": DESCENDANT_SOURCES,
                        "modelProviders": [],
                        "limit": 100,
                        "cursor": cursor,
                    },
                )
                for row in result.get("data", []):
                    # Some older servers ignore the added filter; never treat
                    # unrelated catalog rows as evidence of a reference.
                    if row.get("attachedToThreadId") != ident:
                        continue
                    child_id = row.get("id")
                    status = row.get("status") or {}
                    if (
                        not isinstance(child_id, str)
                        or not child_id
                        or child_id == ident
                        or not m.allowed(child_id)
                    ):
                        raise DeleteBlocked("unverifiable")
                    attached.add(child_id)
                    if status.get("type") not in {"idle", "active", "notLoaded"}:
                        raise DeleteBlocked("unverifiable")
                    if status.get("type") in {"idle", "active"} or is_busy(m.states.get(child_id), status):
                        refs.add(child_id)
                cursor = result.get("nextCursor")
                if not cursor:
                    break
                if cursor in seen or len(seen) >= 10:
                    raise DeleteBlocked("unverifiable")
                seen.add(cursor)
        return attached

    async def check_loaded_descendants(self, ident: str, rpc, *, refs=None, known=None):
        # Read only metadata from the authoritative loaded list, not transcript.
        # A loaded child or fork is a live reference even if currently idle.
        m = self.manager
        loaded = {}
        cursor, seen = None, set()
        while True:
            page = await rpc.call("thread/loaded/list", {"limit": 100, "cursor": cursor})
            for child_id in page.get("data", []):
                if child_id == ident:
                    continue
                meta = (await rpc.call("thread/read", {"threadId": child_id, "includeTurns": False})).get(
                    "thread", {}
                )
                if meta.get("id") != child_id:
                    if refs is not None:
                        raise DeleteBlocked("unverifiable")
                    raise Conflict("已加载会话状态无法完整核对。")
                loaded[child_id] = meta
            cursor = page.get("nextCursor")
            if len(loaded) > 500 or (cursor and (cursor in seen or len(seen) >= 10)):
                if refs is not None:
                    raise DeleteBlocked("unverifiable")
                raise Conflict("已加载会话范围异常。")
            if not cursor:
                break
            seen.add(cursor)

        def related(child_id, meta):
            if refs is not None and child_id in known:
                return True
            fields = (
                ("parentThreadId", "attachedToThreadId", "forkedFromId")
                if refs is not None
                else ("parentThreadId",)
            )
            pending = [meta.get(field) for field in fields]
            visited = {child_id}
            while pending:
                parent = pending.pop()
                if not isinstance(parent, str) or parent in visited:
                    continue
                if parent == ident or (refs is not None and parent in known):
                    return True
                visited.add(parent)
                pending.extend((loaded.get(parent) or {}).get(field) for field in fields)
            return False

        for child_id, meta in loaded.items():
            if not related(child_id, meta):
                continue
            status = meta.get("status") or {}
            if refs is None:
                if (
                    not m.allowed(child_id)
                    or status.get("type") not in {"idle", "notLoaded"}
                    or status.get("activeFlags")
                ):
                    raise Conflict("派生会话仍在执行或超出授权范围。")
                continue
            if not m.allowed(child_id) or status.get("type") not in {"idle", "active", "notLoaded"}:
                raise DeleteBlocked("unverifiable")
            if status.get("type") == "notLoaded" and not is_busy(m.states.get(child_id), status):
                continue
            # Do not expose the count of a related thread from another Codex
            # account. A restricted/unverified relationship still blocks deletion.
            if child_id not in known and child_id not in m.verified and not m.current_created(child_id):
                params = m.saved_params(ident=child_id)
                params["sourceKinds"] = DESCENDANT_SOURCES
                matches = await rpc.call("thread/list", params)
                if not any(row.get("id") == child_id for row in matches.get("data", [])):
                    raise DeleteBlocked("occupied_elsewhere")
            refs.add(child_id)

    async def check_delete_references(self, ident: str, archived: bool, rpc) -> int:
        refs: set[str] = set()
        descendants = await self.safe_to_remove(ident, archived, rpc, refs=refs)
        attached = await self.attached_dependencies(ident, rpc, refs)
        await self.check_loaded_descendants(ident, rpc, refs=refs, known=descendants | attached)
        if refs:
            raise DeleteBlocked("active_references", len(refs))
        if attached:
            raise DeleteBlocked("attached_dependency", 0)
        return 0

    async def change(
        self,
        ident: str,
        action: str,
        *,
        archived: bool = False,
        name: str | None = None,
        before_send: Callable[[], None] | None = None,
    ) -> None:
        m = self.manager
        async with m.scan_lock:
            state = m.states.get(ident)
            async with thread_lock(state):
                rpc, epoch = m.ensure_connected(), m.epoch
                await self.find(ident, archived)
                if action == "delete":
                    await self.check_delete_references(ident, archived, rpc)
                elif action == "archive":
                    await self.safe_to_remove(ident, archived, rpc)
                    await self.check_loaded_descendants(ident, rpc)
                if action in {"archive", "delete"}:
                    latest = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get(
                        "thread", {}
                    )
                    latest_status = latest.get("status") or {}
                    if (
                        latest.get("id") != ident
                        or latest_status.get("type") not in {"idle", "notLoaded"}
                        or latest_status.get("activeFlags")
                    ):
                        if action == "delete":
                            if latest.get("id") == ident and is_busy(state, latest_status):
                                raise DeleteBlocked("active_references", 1)
                            raise DeleteBlocked("unverifiable")
                        raise Conflict("会话状态已变化，无法移除。")
                if m.epoch != epoch or (state is not None and m.states.get(ident) is not state):
                    raise Conflict("会话或账户状态已变化。")
                if (
                    action in {"archive", "delete"}
                    and state
                    and (state.pending or state.async_pending or state.active_turn or state.pending_uncertain)
                ):
                    if action == "delete":
                        raise DeleteBlocked("active_references", 1)
                    raise Conflict("会话状态已变化，无法移除。")
                methods = {
                    "rename": "thread/name/set",
                    "archive": "thread/archive",
                    "unarchive": "thread/unarchive",
                    "delete": "thread/delete",
                }
                params = {"threadId": ident}
                if action == "rename":
                    params["name"] = name
                event_seq = state.event_seq if state else None
                checked_seq = m.last_seq

                def claim():
                    if (
                        m.epoch != epoch
                        or m.rpc is not rpc
                        or (state is not None and m.states.get(ident) is not state)
                    ):
                        raise Conflict("会话或账户状态已变化。")
                    if action in {"archive", "delete"} and (
                        (
                            state is not None
                            and (
                                state.pending
                                or state.async_pending
                                or state.pending_uncertain
                                or state.active_turn
                                or state.event_seq != event_seq
                            )
                        )
                        or (state is None and m.states.get(ident) is not None)
                    ):
                        raise Conflict("会话状态已变化，无法移除。")
                    # A notification received while waiting for the transport
                    # send lock invalidates the just-computed occupancy snapshot.
                    if action == "delete" and m.last_seq != checked_seq:
                        raise DeleteBlocked("unverifiable")
                    if before_send:
                        before_send()

                await rpc.call(methods[action], params, **({"before_send": claim} if before_send else {}))
                if epoch != m.epoch:
                    raise UncertainOperation("账户或连接已变化，请核对结果。")
                if action in {"archive", "delete"}:
                    m.states.pop(ident, None)
                    if action == "delete":
                        m.on_thread_deleted(ident)
                    m.verified.discard(ident)
                    m.created_here.discard(ident)
                    m.removed_at[ident] = m.last_seq
                elif (
                    action == "rename"
                    and state is not None
                    and m.states.get(ident) is state
                    and state.event_seq == event_seq
                ):
                    state.metadata["name"] = name
                m.catalog_changed()
