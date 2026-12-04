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

    async def safe_to_remove(self, ident: str, archived: bool, rpc) -> None:
        m = self.manager
        state = m.states.get(ident)
        if state and (state.pending or state.async_pending or state.pending_uncertain or state.active_turn):
            raise Conflict("正在执行或等待交互的会话不可移除。")
        meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False})).get("thread", {})
        status = meta.get("status") or {}
        if (
            meta.get("id") != ident
            or status.get("type") not in {"idle", "notLoaded"}
            or status.get("activeFlags")
        ):
            raise Conflict("会话状态未知或仍在运行，无法移除。")
        # Check descendants rather than assuming an idle parent implies idle children.
        cursor = None
        seen = set()
        for archived_children in (False, True):
            cursor = None
            seen.clear()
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
                    child_status = child.get("status") or {}
                    if (
                        not m.allowed(child.get("id", ""))
                        or child_status.get("type") not in {"idle", "notLoaded"}
                        or child_status.get("activeFlags")
                    ):
                        raise Conflict("派生会话仍在执行、状态未知或超出授权范围。")
                cursor = result.get("nextCursor")
                if not cursor:
                    break
                if cursor in seen:
                    raise Conflict("派生会话列表不完整，无法安全移除。")
                seen.add(cursor)

    async def check_loaded_descendants(self, ident: str, rpc):
        # Persisted ancestry may omit a just-spawned child. Inspect loaded metadata only, never its transcript.
        loaded = {}
        cursor = None
        seen = set()
        while True:
            page = await rpc.call("thread/loaded/list", {"limit": 100, "cursor": cursor})
            for child_id in page.get("data", []):
                if child_id == ident:
                    continue
                meta = (await rpc.call("thread/read", {"threadId": child_id, "includeTurns": False})).get(
                    "thread", {}
                )
                if meta.get("id") != child_id:
                    raise Conflict("已加载会话状态无法完整核对。")
                loaded[child_id] = meta
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if cursor in seen or len(loaded) > 500:
                raise Conflict("已加载会话范围异常。")
            seen.add(cursor)
        for child_id, meta in loaded.items():
            parent = meta.get("parentThreadId")
            visited = set()
            while parent and parent not in visited:
                if parent == ident:
                    status = meta.get("status") or {}
                    if (
                        not self.manager.allowed(child_id)
                        or status.get("type") not in {"idle", "notLoaded"}
                        or status.get("activeFlags")
                    ):
                        raise Conflict("派生会话仍在执行或超出授权范围。")
                    break
                visited.add(parent)
                parent = (loaded.get(parent) or {}).get("parentThreadId")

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
                if action in {"archive", "delete"}:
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
                        raise Conflict("会话状态已变化，无法移除。")
                if m.epoch != epoch or (state is not None and m.states.get(ident) is not state):
                    raise Conflict("会话或账户状态已变化。")
                if (
                    action in {"archive", "delete"}
                    and state
                    and (state.pending or state.async_pending or state.active_turn or state.pending_uncertain)
                ):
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
