"""Official, user-initiated thread lifecycle operations only."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from collections.abc import Callable

from .domain import ThreadFacts, Conflict, UncertainOperation, SAVED_SOURCES
from .session_scan import (
    InvalidNativeResponse,
    catalog_page,
    loaded_page,
    read_thread,
    spawn_parent,
    valid_id,
)
from .sessions import SessionManager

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
    facts = ThreadFacts.observe({"status": status}, state)
    return facts.status == "active" or bool(facts.flags) or facts.local_activity


@asynccontextmanager
async def thread_lock(state):
    if state is None:
        yield
    else:
        async with state.lock:
            yield


@dataclass
class DeleteInspection:
    """Fresh, account-checked observations for one inspection or write attempt."""

    refs: set[str] = field(default_factory=set)
    items: dict[str, dict] = field(default_factory=dict)
    candidates: set[str] = field(default_factory=set)

    def record(self, row, relation, busy=False):
        ident = row["id"]
        previous = self.items.get(ident)
        if previous and previous["relation"] == "attached":
            relation = "attached"
        name = row.get("name") or ""
        self.items[ident] = {
            "threadId": ident,
            "title": name.strip()[:120] or (previous or {}).get("title"),
            "relation": relation,
            "status": "active" if busy else row["status"]["type"],
            "persistent": relation in {"attached", "fork"} and not row.get("ephemeral"),
            "canInclude": False,
        }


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
        rows, _ = catalog_page(result)
        for item in rows:
            if item.get("id") == ident and m.eligible(item) and not item.get("ephemeral"):
                return item
        if not archived and m.current_created(ident):
            meta = await self.metadata(rpc, ident)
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

    @staticmethod
    async def metadata(rpc, ident):
        return read_thread(await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}), ident)

    async def safe_to_remove(self, ident: str, archived: bool, rpc, *, inspection=None) -> set[str]:
        refs = inspection.refs if inspection is not None else None
        m = self.manager
        state = m.states.get(ident)
        if is_busy(state, {}):
            if refs is None:
                raise Conflict("正在执行或等待交互的会话不可移除。")
            refs.add(ident)
        meta = await self.metadata(rpc, ident)
        status = meta.get("status") or {}
        if meta.get("id") != ident or status.get("type") not in {"idle", "notLoaded", "active"}:
            if refs is not None:
                raise DeleteBlocked("unverifiable")
            raise Conflict("会话状态未知或仍在运行，无法移除。")
        if is_busy(state, status):
            if refs is None:
                raise Conflict("会话状态未知或仍在运行，无法移除。")
            refs.add(ident)
        if refs is not None and ident in refs:
            inspection.record(meta, "self", busy=True)
        # Current-account persisted descendants can be active even if the
        # parent is idle. Count each verified ID only once across all sources.
        descendants = set()
        parents = {}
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
                rows, cursor = catalog_page(result)
                for child in rows:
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
                    if inspection is not None:
                        parent = child.get("parentThreadId") or spawn_parent(child, include_saved=True)
                        if not parent or parents.setdefault(child_id, parent) != parent:
                            raise DeleteBlocked("unverifiable")
                    busy = is_busy(m.states.get(child_id), child_status)
                    if busy or (inspection is not None and child_status["type"] == "idle"):
                        if refs is None:
                            raise Conflict("派生会话仍在执行、状态未知或超出授权范围。")
                        refs.add(child_id)
                        inspection.record(child, "descendant", busy)
                if cursor is None:
                    break
                if cursor in seen or len(seen) >= 10:
                    if refs is not None:
                        raise DeleteBlocked("unverifiable")
                    raise Conflict("派生会话列表不完整，无法安全移除。")
                seen.add(cursor)
        # Older daemons can ignore an unknown ancestor filter. Before
        # exposing any names, prove every chain ends at the requested root.
        verified = {ident}
        for child_id in parents:
            path = set()
            while child_id not in verified:
                if child_id in path or child_id not in parents:
                    raise DeleteBlocked("unverifiable")
                path.add(child_id)
                child_id = parents[child_id]
            verified.update(path)
        return descendants

    async def attached_dependencies(self, ident: str, rpc, inspection) -> set[str]:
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
                        "useStateDbOnly": True,
                        "archived": archived,
                        "currentAccountOnly": True,
                        "sourceKinds": DESCENDANT_SOURCES,
                        "modelProviders": [],
                        "limit": 100,
                        "cursor": cursor,
                    },
                )
                rows, cursor = catalog_page(result)
                for row in rows:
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
                    if status.get("type") not in {"idle", "active", "notLoaded"}:
                        raise DeleteBlocked("unverifiable")
                    busy = is_busy(m.states.get(child_id), status)
                    inspection.record(row, "attached", busy)
                    if status["type"] in {"idle", "active"} or busy:
                        inspection.refs.add(child_id)
                    # Match the native saved-side-chat predicate. Never infer
                    # eligibility from a display name or attachment alone.
                    if (
                        status["type"] == "notLoaded"
                        and not busy
                        and not row.get("ephemeral")
                        and not row.get("parentThreadId")
                        and row.get("forkedFromId") == ident
                        and row.get("threadSource") == "tui_side_chat"
                        and child_id not in m.states
                    ):
                        if child_id not in attached:
                            inspection.candidates.add(child_id)
                    else:
                        inspection.candidates.discard(child_id)
                    attached.add(child_id)
                if cursor is None:
                    break
                if cursor in seen or len(seen) >= 10:
                    raise DeleteBlocked("unverifiable")
                seen.add(cursor)
        return attached

    async def check_loaded_descendants(self, ident: str, rpc, *, inspection=None, known=None):
        refs = inspection.refs if inspection is not None else None
        # Read only metadata from the authoritative loaded list, not transcript.
        # A loaded child or fork is a live reference even if currently idle.
        m = self.manager
        loaded = {}
        cursor, seen = None, set()
        while True:
            page = await rpc.call("thread/loaded/list", {"limit": 100, "cursor": cursor})
            ids, cursor = loaded_page(page, seen)
            if len(set(ids).union(loaded).difference({ident})) > 500 or len(seen) > 10:
                if refs is not None:
                    raise DeleteBlocked("unverifiable")
                raise Conflict("已加载会话范围异常。")
            for child_id in ids:
                if child_id == ident:
                    continue
                if not m.allowed(child_id):
                    if refs is not None:
                        raise DeleteBlocked("unverifiable")
                    raise Conflict("已加载会话状态无法完整核对。")
                if child_id not in loaded:
                    loaded[child_id] = await self.metadata(rpc, child_id)
            if cursor is None:
                break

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
            busy = is_busy(m.states.get(child_id), status)
            if status["type"] == "notLoaded" and not busy:
                if child_id in inspection.candidates:
                    raise DeleteBlocked("unverifiable")
                continue
            # Do not expose the count of a related thread from another Codex
            # account. A restricted/unverified relationship still blocks deletion.
            if child_id not in known and not m.current_created(child_id):
                params = m.saved_params(ident=child_id)
                params["sourceKinds"] = DESCENDANT_SOURCES
                matches = await rpc.call("thread/list", params)
                rows, _ = catalog_page(matches)
                if not any(row.get("id") == child_id for row in rows):
                    raise DeleteBlocked("occupied_elsewhere")
            refs.add(child_id)
            if meta.get("attachedToThreadId") == ident:
                relation = "attached"
            elif meta.get("forkedFromId") == ident:
                relation = "fork"
            else:
                relation = "descendant"
            inspection.record(meta, relation, busy)

    @staticmethod
    async def side_chat_is_leaf(rpc, ident):
        # Native thread/delete includes the entire spawn subtree of each
        # selected side chat. An unconfirmed subtree must never be included.
        for key in ("ancestorThreadId", "attachedToThreadId"):
            for archived in (False, True):
                cursor, seen = None, set()
                while True:
                    rows, cursor = catalog_page(
                        await rpc.call(
                            "thread/list",
                            {
                                key: ident,
                                "archived": archived,
                                "currentAccountOnly": True,
                                "sourceKinds": DESCENDANT_SOURCES,
                                "modelProviders": [],
                                "useStateDbOnly": True,
                                "limit": 1,
                                "cursor": cursor,
                            },
                        ),
                        seen,
                    )
                    if rows or len(seen) > 10:
                        return False
                    if not cursor:
                        break
        return True

    async def check_delete_references(
        self, ident: str, archived: bool, rpc, *, details=None, saved_side_chat_ids=()
    ) -> int:
        inspection = details if details is not None else DeleteInspection()
        descendants = await self.safe_to_remove(ident, archived, rpc, inspection=inspection)
        attached = await self.attached_dependencies(ident, rpc, inspection)
        await self.check_loaded_descendants(ident, rpc, inspection=inspection, known=descendants | attached)
        if inspection.refs:
            raise DeleteBlocked("active_references", len(inspection.refs))
        if saved_side_chat_ids and set(saved_side_chat_ids) != attached:
            raise DeleteBlocked("unverifiable")
        if not attached:
            return 0
        if (
            (details is not None or saved_side_chat_ids)
            and len(attached) <= 20
            and not descendants
            and inspection.candidates == attached
        ):
            for child_id in sorted(attached):
                if not await self.side_chat_is_leaf(rpc, child_id):
                    break
            else:
                if saved_side_chat_ids:
                    return 0
                for child_id in attached:
                    inspection.items[child_id]["canInclude"] = True
        raise DeleteBlocked("attached_dependency", 0)

    async def delete_diagnostics(self, ident: str, archived: bool = False) -> dict:
        m = self.manager
        async with m.scan_lock:
            rpc, epoch = m.ensure_connected(), m.epoch
            await self.find(ident, archived)
            details = DeleteInspection()
            reason, count = None, 0
            try:
                await self.check_delete_references(ident, archived, rpc, details=details)
            except DeleteBlocked as error:
                reason, count = error.reason, error.reference_count
            except InvalidNativeResponse:
                reason, count = "unverifiable", None
            if m.epoch != epoch or m.rpc is not rpc or not m.allowed(ident):
                raise Conflict("会话或账户状态已变化。")
            if any(not m.allowed(child_id) for child_id in details.items):
                reason, count = "unverifiable", None
            items = list(details.items.values()) if count is not None else []
            return {
                "reason": reason,
                "activeReferenceCount": count,
                "items": items[:50],
                "truncated": len(items) > 50,
            }

    async def change(
        self,
        ident: str,
        action: str,
        *,
        archived: bool = False,
        name: str | None = None,
        saved_side_chat_ids: tuple[str, ...] = (),
        before_send: Callable[[], None] | None = None,
    ) -> None:
        m = self.manager
        saved_side_chat_ids = tuple(saved_side_chat_ids)
        if saved_side_chat_ids and (
            action != "delete"
            or len(saved_side_chat_ids) > 20
            or any(
                not valid_id(child) or child == ident or not m.allowed(child) for child in saved_side_chat_ids
            )
            or len(set(saved_side_chat_ids)) != len(saved_side_chat_ids)
        ):
            raise DeleteBlocked("unverifiable")
        async with m.scan_lock:
            state = m.states.get(ident)
            async with thread_lock(state):
                rpc, epoch = m.ensure_connected(), m.epoch
                await self.find(ident, archived)
                snapshot_seq = m.last_seq
                if action == "delete":
                    await self.check_delete_references(
                        ident, archived, rpc, saved_side_chat_ids=saved_side_chat_ids
                    )
                elif action == "archive":
                    await self.safe_to_remove(ident, archived, rpc)
                    await self.check_loaded_descendants(ident, rpc)
                if action in {"archive", "delete"}:
                    latest = await self.metadata(rpc, ident)
                    latest_status = latest.get("status") or {}
                    native = ThreadFacts.observe(latest)
                    if (
                        latest.get("id") != ident
                        or native.status not in {"idle", "notLoaded"}
                        or native.flags
                    ):
                        if action == "delete":
                            if latest.get("id") == ident and is_busy(state, latest_status):
                                raise DeleteBlocked("active_references", 1)
                            raise DeleteBlocked("unverifiable")
                        raise Conflict("会话状态已变化，无法移除。")
                if m.epoch != epoch or (state is not None and m.states.get(ident) is not state):
                    raise Conflict("会话或账户状态已变化。")
                if action in {"archive", "delete"} and state and state.facts().local_activity:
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
                if saved_side_chat_ids:
                    params["savedSideChatIds"] = list(saved_side_chat_ids)
                if action == "rename":
                    params["name"] = name
                event_seq = state.event_seq if state else None
                checked_seq = snapshot_seq if saved_side_chat_ids else m.last_seq

                def claim():
                    if (
                        m.epoch != epoch
                        or m.rpc is not rpc
                        or (state is not None and m.states.get(ident) is not state)
                    ):
                        raise Conflict("会话或账户状态已变化。")
                    if action in {"archive", "delete"} and (
                        (state is not None and (state.facts().local_activity or state.event_seq != event_seq))
                        or (state is None and m.states.get(ident) is not None)
                    ):
                        raise Conflict("会话状态已变化，无法移除。")
                    # A notification received while waiting for the transport
                    # send lock invalidates the just-computed occupancy snapshot.
                    if action == "delete" and m.last_seq != checked_seq:
                        raise DeleteBlocked("unverifiable")
                    if saved_side_chat_ids and (
                        not m.allowed(ident)
                        or any(not m.allowed(child) or child in m.states for child in saved_side_chat_ids)
                    ):
                        raise DeleteBlocked("unverifiable")
                    if before_send:
                        before_send()

                await rpc.call(
                    methods[action],
                    params,
                    **({"before_send": claim} if before_send or saved_side_chat_ids else {}),
                )
                if epoch != m.epoch:
                    raise UncertainOperation("账户或连接已变化，请核对结果。")
                if action in {"archive", "delete"}:
                    for child in saved_side_chat_ids:
                        m.remove_thread(child, deleted=True)
                    m.remove_thread(ident, deleted=action == "delete")
                    return
                if (
                    action == "rename"
                    and state is not None
                    and m.states.get(ident) is state
                    and state.event_seq == event_seq
                ):
                    state.metadata["name"] = name
                m.catalog_changed()
