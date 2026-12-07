from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import random
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

from .rpc import AppServer, RpcError
from .async_questions import AsyncQuestion
from .transport import AppServerTransport, LocalUnixTransport, TransportFailure
from .domain import (
    MAX_TURNS,
    HISTORY_PAGE_SIZE,
    TRANSCRIPT_PAGE_SIZE,
    TRANSCRIPT_PAGE_BYTES,
    budget_item,
    approval_item,
    json_bytes,
    CHAT_ITEM_TYPES,
    ACTIVITY_ITEM_TYPES,
    SAVED_PAGE_SIZE,
    SAVED_SOURCES,
    MAX_TEXT,
    APPROVALS,
    QUESTION,
    PERMISSION,
    Conflict,
    UncertainOperation,
    Pending,
    ThreadState,
    trim,
    display_item,
    merge_item_timing,
    display_turn,
    has_activity,
    item_field,
    item_timing,
    message_time,
)

__all__ = [
    "SessionManager",
    "ThreadState",
    "Pending",
    "Conflict",
    "UncertainOperation",
    "APPROVALS",
    "QUESTION",
    "PERMISSION",
    "trim",
]

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReadScope:
    state: ThreadState
    epoch: str
    removed_at: int
    live: bool


class SessionManager:
    def __init__(
        self,
        socket: Path,
        allowlist: frozenset[str] = frozenset(),
        *,
        transport_factory: Callable[[], AppServerTransport] | None = None,
        reconnect: bool = True,
    ):
        self.socket = socket
        self.transport_factory = transport_factory or (lambda: LocalUnixTransport(socket))
        self.reconnect = reconnect
        self.allowlist = allowlist
        self.states: dict[str, ThreadState] = {}
        self.rpc: AppServer | None = None
        self.connected = False
        self.revision = 0
        self.watchers: set[asyncio.Queue] = set()
        self.task: asyncio.Task | None = None
        self.scan_lock = asyncio.Lock()
        self.scan_wakeup = asyncio.Event()
        self.epoch = str(uuid4())
        self.synchronized = False
        self.last_seq = 0
        self.last_control_seq = 0
        self.usage_revision = 0
        self.preferences_revision = 0
        self.catalog_revision = 0
        self.removed_at: dict[str, int] = {}
        self.verified: set[str] = set()
        self.created_here: set[str] = set()
        self.claim_interaction = None
        self.on_resolved = lambda operation_id: None
        self.on_thread_deleted = lambda ident: None
        self.on_disconnect = lambda: None

    def changed(self) -> None:
        self.revision += 1
        for q in self.watchers:
            if q.empty():
                q.put_nowait(self.revision)

    def catalog_changed(self) -> None:
        self.catalog_revision += 1
        self.changed()

    def allowed(self, ident: str) -> bool:
        return not self.allowlist or ident in self.allowlist

    def eligible(self, meta: dict) -> bool:
        source = meta.get("source")
        return (
            bool(meta.get("id"))
            and self.allowed(meta["id"])
            and not meta.get("parentThreadId")
            and not meta.get("attachedToThreadId")
            and not (isinstance(source, dict) and "subAgent" in source)
        )

    def state(self) -> dict:
        return {
            "connected": self.connected and self.synchronized,
            "revision": self.revision,
            "epoch": self.epoch,
            "usageRevision": self.usage_revision,
            "preferencesRevision": self.preferences_revision,
            "catalogRevision": self.catalog_revision,
            "restricted": bool(self.allowlist),
            "threads": sorted(
                (
                    s.summary()
                    for s in self.states.values()
                    if s.metadata.get("status", {}).get("type") != "notLoaded"
                    and (not self.connected or self.synchronized or s.id in self.verified)
                ),
                key=lambda t: (not t["needsAttention"], -(t["lastInputAt"] or 0), t["id"]),
            ),
        }

    def current_created(self, ident: str) -> bool:
        """An unmaterialized thread created on this account/connection is not a historical guess."""
        state = self.states.get(ident)
        return bool(
            ident in self.created_here
            and ident in self.verified
            and self.synchronized
            and state
            and state.attached
            and self.eligible(state.metadata)
            and not state.metadata.get("ephemeral")
            and state.metadata.get("status", {}).get("type") != "notLoaded"
        )

    def require(self, ident: str) -> ThreadState:
        s = self.states.get(ident)
        if (
            s is None
            or not self.allowed(ident)
            or (
                self.connected
                and not self.synchronized
                and ident not in self.verified
                and isinstance(self.rpc, AppServer)
            )
        ):
            raise KeyError(ident)
        return s

    async def read_scope(self, ident: str, *, archived: bool = False) -> ReadScope:
        """Authorize a read without subscribing to, or waking, a saved thread."""
        if not self.allowed(ident):
            raise KeyError(ident)
        epoch, removed = self.epoch, self.removed_at.get(ident, 0)
        try:
            live = self.require(ident)
        except KeyError:
            live = None
        if not archived and live is not None and live.metadata.get("status", {}).get("type") != "notLoaded":
            return ReadScope(live, epoch, removed, True)
        rpc = self.ensure_connected()
        params = self.saved_params(ident=ident)
        params["useStateDbOnly"] = True
        if archived:
            params["archived"] = True
        result = await rpc.call("thread/list", params)
        if epoch != self.epoch or removed != self.removed_at.get(ident, 0):
            raise Conflict("会话状态已变化。")
        meta = next(
            (
                item
                for item in result.get("data", [])
                if item.get("id") == ident and self.eligible(item) and not item.get("ephemeral")
            ),
            None,
        )
        if meta is None:
            raise KeyError(ident)
        # Catalogue membership alone is never permission to send inputs or approve.
        readonly = dict(meta, status={"type": "notLoaded"}, canAcceptDirectInput=False)
        return ReadScope(ThreadState(ident, readonly), epoch, removed, False)

    def validate_read(self, scope: ReadScope) -> None:
        if (
            scope.epoch != self.epoch
            or scope.removed_at != self.removed_at.get(scope.state.id, 0)
            or (scope.live and self.states.get(scope.state.id) is not scope.state)
        ):
            raise Conflict("会话状态已变化。")

    @staticmethod
    def empty_live_thread(state: ThreadState) -> bool:
        return (
            state.metadata.get("status", {}).get("type") == "idle"
            and not state.turns
            and not state.active_turn
            and not state.pending
            and not state.pending_uncertain
        )

    def confirm_unmaterialized(self, scope: ReadScope, error: RpcError) -> bool:
        self.validate_read(scope)
        return (
            scope.live and error.reason == "history_not_materialized" and self.empty_live_thread(scope.state)
        )

    async def read_item_page(self, scope: ReadScope, params: dict) -> dict:
        """A loaded empty thread has no saved item history until its first message."""
        rpc = self.ensure_connected()
        try:
            return await rpc.call("thread/items/list", params)
        except RpcError as exc:
            self.validate_read(scope)
            if (
                exc.reason != "items_list_unavailable"
                or params.get("cursor") is not None
                or params.get("turnId") is not None
                or not scope.live
                or not self.empty_live_thread(scope.state)
            ):
                raise
            # v0.173 may report items/list unsupported for an unmaterialized
            # thread. Verify the precise condition with the official turn list;
            # an unsupported method or a genuinely missing history is not empty.
            try:
                probe = await rpc.call(
                    "thread/turns/list",
                    {
                        "threadId": scope.state.id,
                        "limit": 1,
                        "itemsView": "notLoaded",
                        "sortDirection": "desc",
                    },
                )
            except RpcError as probe_error:
                if not self.confirm_unmaterialized(scope, probe_error):
                    raise exc from None
            else:
                self.validate_read(scope)
                if probe.get("data") != [] or probe.get("nextCursor"):
                    raise exc from None
            self.validate_read(scope)
            if not self.empty_live_thread(scope.state):
                raise Conflict("会话已开始，请刷新消息记录。")
            return {"data": [], "nextCursor": None}

    def event(self, msg: dict, seq: int) -> None:
        self.last_seq = max(self.last_seq, seq)
        if msg["method"] != "item/agentMessage/delta":
            self.last_control_seq = max(self.last_control_seq, seq)
        p = msg.get("params") or {}
        if msg["method"] == "account/rateLimits/updated":
            self.usage_revision += 1
            self.changed()
            return
        if msg["method"] == "account/updated":
            self.scan_wakeup.set()
            self.epoch = str(uuid4())
            self.synchronized = False
            self.verified.clear()
            self.created_here.clear()
            self.states.clear()
            self.removed_at.clear()
            self.on_disconnect()
            self.changed()
            return
        ident = p.get("threadId") or p.get("thread", {}).get("id")
        if not ident or not self.allowed(ident):
            return
        if msg["method"] in (
            "thread/started",
            "thread/name/updated",
            "thread/archived",
            "thread/unarchived",
            "thread/deleted",
            "thread/closed",
        ):
            self.catalog_changed()
        if msg["method"] == "thread/started":
            self.scan_wakeup.set()
        if (
            msg["method"] == "thread/started"
            and ident in self.verified
            and self.eligible(p.get("thread", {}))
            and ident not in self.states
        ):
            self.states[ident] = ThreadState(ident, p["thread"])
        s = self.states.get(ident)
        if msg["method"] in ("thread/closed", "thread/archived", "thread/deleted") or (
            msg["method"] == "thread/status/changed" and p.get("status", {}).get("type") == "notLoaded"
        ):
            self.states.pop(ident, None)
            if msg["method"] == "thread/deleted":
                self.on_thread_deleted(ident)
            self.verified.discard(ident)
            self.created_here.discard(ident)
            self.removed_at[ident] = seq
            if len(self.removed_at) > 4096:
                self.removed_at.pop(next(iter(self.removed_at)))
            self.changed()
            return
        if s is None:
            return
        s.event_seq = max(s.event_seq, seq)
        if msg["method"] == "serverRequest/resolved":
            for req in s.pending.values():
                if req.request_id == p.get("requestId") and req.operation_id:
                    self.on_resolved(req.operation_id)
        if s.buffer is not None and "id" not in msg and msg["method"] != "serverRequest/resolved":
            s.buffer.append((msg, seq))
        else:
            s.apply(msg)
        self.changed()

    async def attach(
        self, s: ThreadState, *, strict: bool = False, before_send: Callable[[], None] | None = None
    ) -> None:
        if not self.rpc or self.states.get(s.id) is not s or s.attached or monotonic() < s.attach_retry:
            return
        s.attach_retry = monotonic() + 5
        s.buffer = []
        epoch = self.epoch
        try:
            # No model, cwd, sandbox or approval overrides.
            result, barrier = await self.rpc.request(
                "thread/resume",
                {
                    "threadId": s.id,
                    "excludeTurns": True,
                    "initialTurnsPage": {"limit": MAX_TURNS, "itemsView": "full", "sortDirection": "desc"},
                },
                **({"before_send": before_send} if before_send else {}),
            )
            if self.states.get(s.id) is not s or self.epoch != epoch:
                return
            if result["thread"].get("id") != s.id:
                raise Conflict("Codex 返回的会话 ID 不匹配，请刷新核对。")
            s.update_metadata(result["thread"])
            s.settings.update(
                {
                    k: result[k]
                    for k in ("model", "modelProvider", "serviceTier", "activePermissionProfile")
                    if k in result
                }
            )
            if "reasoningEffort" in result:
                s.settings["effort"] = result["reasoningEffort"]
            page = result.get("initialTurnsPage")
            if page is None:
                try:
                    page, barrier = await self.rpc.request(
                        "thread/turns/list",
                        {"threadId": s.id, "limit": MAX_TURNS, "itemsView": "full", "sortDirection": "desc"},
                    )
                except RpcError as exc:
                    if exc.reason != "history_not_materialized" or not self.empty_live_thread(s):
                        raise
                    # Resume itself succeeded; the blank thread has no turns yet.
                    page = {"data": [], "nextCursor": None}
            if self.states.get(s.id) is not s or self.epoch != epoch:
                return
            # Turn snapshots can omit per-item timestamps. Read only the latest
            # message and latest user item (which may be a steer) for exact times.
            newest = [
                (turn["id"], item)
                for turn in page.get("data", [])
                for item in reversed(turn.get("items", []))
                if item.get("type") in CHAT_ITEM_TYPES and item.get("id") and item_field(item, "text")
            ]
            latest_by_turn: dict[str, dict] = {}
            for candidate in (
                next(iter(newest), None),
                next((x for x in newest if x[1]["type"] == "userMessage"), None),
            ):
                if candidate and not item_timing(candidate[1]):
                    turn_id, item = candidate
                    latest_by_turn.setdefault(turn_id, {})[item["id"]] = item
            for turn_id, items in latest_by_turn.items():
                try:
                    timing = await self.rpc.call(
                        "thread/items/read", {"threadId": s.id, "turnId": turn_id, "itemIds": list(items)}
                    )
                    for entry in timing.get("data", []):
                        ident = (entry.get("item") or {}).get("id")
                        if entry.get("turnId") == turn_id and ident in items:
                            items[ident].update(item_timing(entry))
                except RpcError:
                    # Older versions may not supply individual message timing.
                    pass
            if self.states.get(s.id) is not s or self.epoch != epoch:
                return
            s.hydrate(page)
            s.pending_uncertain = False
            s.attached = True
            s.attach_note = ""
            # Resume's snapshot and response form an in-band barrier. Apply only later transcript events.
            for msg, seq in s.buffer or []:
                if seq > barrier:
                    s.apply(msg)
        except RpcError:
            # New threads may not have a persisted rollout yet. Keep discovery and retry without changing them.
            s.attach_note = "尚未能订阅实时记录；新会话首次消息落盘后会自动重试。"
            for msg, _ in s.buffer or []:
                s.apply(msg)
            if strict:
                raise
        finally:
            s.buffer = None
            self.changed()

    async def refresh(self) -> dict:
        rpc = self.ensure_connected()
        previous = dict(self.states)
        epoch = self.epoch
        starting_seq = self.last_seq
        ids: dict[str, None] = {}
        cursor = None
        cursors = set()
        while True:
            result = await rpc.call("thread/loaded/list", {"cursor": cursor, "limit": 100})
            ids.update(dict.fromkeys(i for i in result.get("data", []) if self.allowed(i)))
            cursor = result.get("nextCursor")
            if not cursor:
                break
            if cursor in cursors:
                raise Conflict("会话分页异常，请稍后重新扫描。")
            cursors.add(cursor)
        # Membership must be confirmed by the current-account catalog before exposing or attaching a loaded thread.
        verified = set()
        candidates = list(ids)
        for offset in range(0, len(candidates), 100):
            subset = candidates[offset : offset + 100]
            params = self.saved_params()
            params.update(includedThreadIds=subset, limit=100)
            seen = set()
            while True:
                page = await rpc.call("thread/list", params)
                verified.update(
                    t["id"] for t in page.get("data", []) if self.eligible(t) and t["id"] in subset
                )
                next_cursor = page.get("nextCursor")
                if not next_cursor:
                    break
                if next_cursor in seen:
                    raise Conflict("会话分页异常。")
                seen.add(next_cursor)
                params["cursor"] = next_cursor
        if self.epoch != epoch:
            raise Conflict("账户或连接已变化。")
        ids = {
            ident: None
            for ident in ids
            if (ident in verified or ident in self.created_here)
            and self.removed_at.get(ident, 0) <= starting_seq
        }
        self.verified = set(ids)
        for ident in set(previous) - set(ids):
            # Do not discard a new session announced while scanning the snapshot.
            if self.states.get(ident) is previous[ident]:
                self.states.pop(ident, None)
                self.changed()
        unreadable = 0
        for ident in ids:
            try:
                data, barrier = await rpc.request("thread/read", {"threadId": ident, "includeTurns": False})
            except RpcError:
                unreadable += 1
                continue
            if self.epoch != epoch:
                raise Conflict("账户或连接已变化。")
            if self.removed_at.get(ident, 0) > starting_seq:
                continue
            meta = data["thread"]
            if (
                meta.get("id") != ident
                or not self.eligible(meta)
                or meta.get("status", {}).get("type") == "notLoaded"
            ):
                if self.states.pop(ident, None) is not None:
                    self.changed()
                continue
            s = self.states.get(ident)
            if s is None:
                s = self.states[ident] = ThreadState(ident, meta)
                self.changed()
            elif s.metadata != meta and s.event_seq <= barrier:
                s.update_metadata(meta)
                self.changed()
        # Discover all metadata first so a slow/unavailable history does not hide later sessions.
        for s in list(self.states.values()):
            await self.attach(s)
        if self.epoch != epoch:
            raise Conflict("账户或连接已变化。")
        if not self.synchronized:
            self.synchronized = True
            self.changed()
        return {
            "total": len(self.states),
            "added": len(set(self.states) - set(previous)),
            "removed": len(set(previous) - set(self.states)),
            "unreadable": unreadable,
        }

    async def scan(self) -> dict:
        """Serialize on-demand and automatic scans of the same shared daemon."""
        async with self.scan_lock:
            return await self.refresh()

    def saved_params(self, cursor: str | None = None, search: str = "", ident: str | None = None) -> dict:
        """Restrict persisted history at the server, not just in the browser."""
        params = {
            "cursor": cursor,
            "limit": SAVED_PAGE_SIZE,
            "archived": False,
            "currentAccountOnly": True,
            "sortKey": "updated_at",
            "sortDirection": "desc",
            "sourceKinds": SAVED_SOURCES,
            "modelProviders": [],
        }
        if ident is not None:
            params["includedThreadIds"] = [ident]
        elif self.allowlist and len(self.allowlist) <= 100:
            params["includedThreadIds"] = sorted(self.allowlist)
        if search:
            params["searchTerm"] = search
        return params

    async def saved_threads(
        self, cursor: str | None, search: str, archived: bool = False, *, catalog: bool = False
    ) -> dict:
        rpc = self.ensure_connected()
        search = search.strip()
        exact_id = None
        try:
            if search and str(UUID(search)) == search.lower():
                exact_id = search.lower()
        except ValueError:
            pass
        if exact_id and not self.allowed(exact_id):
            return {"threads": [], "nextCursor": None}
        params = self.saved_params(cursor, "" if exact_id else search, exact_id)
        params["archived"] = archived
        if catalog:
            # Match the native Agents overview's indexed metadata, without
            # replaying rollouts or attaching every persisted thread.
            params.update(sortKey="recency_at", useStateDbOnly=True, limit=100)
        epoch = self.epoch
        result = await rpc.call("thread/list", params)
        if epoch != self.epoch:
            raise Conflict("账户或连接已变化。")
        threads = []
        for meta in result.get("data", []):
            if (
                self.eligible(meta)
                and (exact_id is None or meta["id"] == exact_id)
                and not meta.get("ephemeral")
                and (catalog or archived or meta.get("status", {}).get("type") == "notLoaded")
                and (catalog or meta["id"] not in self.states)
            ):
                if catalog:
                    # The live stream, not the catalog, authorizes live actions.
                    # Cold metadata is deliberately passive even during scan races.
                    readonly = dict(meta, status={"type": "notLoaded"}, canAcceptDirectInput=False)
                    threads.append(ThreadState(meta["id"], readonly).summary())
                else:
                    threads.append(ThreadState(meta["id"], meta).summary())
        return {"threads": threads, "nextCursor": result.get("nextCursor")}

    async def resume_saved(self, ident: str, *, before_send: Callable[[], None] | None = None) -> dict:
        """Explicitly wake one saved thread, with no new turn or execution-policy overrides."""
        if not self.allowed(ident):
            raise KeyError(ident)
        async with self.scan_lock:
            rpc = self.ensure_connected()
            existing = self.states.get(ident)
            # Revalidate membership of this ID in the current account's non-archived saved threads.
            epoch = self.epoch
            result = await rpc.call("thread/list", self.saved_params(ident=ident))
            if epoch != self.epoch:
                raise Conflict("账户或连接已变化。")
            meta = next(
                (
                    t
                    for t in result.get("data", [])
                    if t.get("id") == ident and self.eligible(t) and not t.get("ephemeral")
                ),
                None,
            )
            if meta is None:
                raise KeyError(ident)
            if (
                existing
                and existing.attached
                and existing.metadata.get("status", {}).get("type") != "notLoaded"
            ):
                return {"thread": existing.summary()}
            self.verified.add(ident)
            s = existing or ThreadState(ident, meta)
            self.states[ident] = s
            s.attach_retry = 0
            try:
                await self.attach(s, strict=True, before_send=before_send)
                if (
                    not s.attached
                    or self.states.get(ident) is not s
                    or s.metadata.get("status", {}).get("type") == "notLoaded"
                ):
                    raise Conflict("会话尚未成功加载，请刷新状态后重试。")
                self.changed()
                return {"thread": s.summary()}
            except BaseException:
                # Do not leave a phantom live thread or automatically retry a user-initiated restore.
                if not existing and self.states.get(ident) is s and not s.attached:
                    self.states.pop(ident, None)
                    self.changed()
                raise

    async def run(self) -> None:
        delay = 1.0
        while True:
            self.epoch = str(uuid4())
            self.last_seq = 0
            self.last_control_seq = 0
            self.removed_at.clear()
            self.verified.clear()
            self.created_here.clear()
            self.synchronized = False
            self.rpc = None
            retry = True
            try:
                self.rpc = AppServer(self.transport_factory(), self.event)
                await self.rpc.connect()
                self.connected = True
                self.changed()
                while not self.rpc.closed.is_set():
                    self.scan_wakeup.clear()
                    try:
                        await self.scan()
                    except Conflict:
                        # Initialization/account updates can invalidate a scan while it is in flight.
                        # Reconcile on the same connection instead of reconnecting into the same race.
                        self.synchronized = False
                        self.changed()
                        await asyncio.sleep(0.5)
                        continue
                    delay = 1.0
                    closed = asyncio.create_task(self.rpc.closed.wait())
                    wakeup = asyncio.create_task(self.scan_wakeup.wait())
                    try:
                        await asyncio.wait({closed, wakeup}, timeout=5, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        for waiter in (closed, wakeup):
                            waiter.cancel()
                        await asyncio.gather(closed, wakeup, return_exceptions=True)
            except asyncio.CancelledError:
                raise
            except TransportFailure as exc:
                retry = exc.retryable
                log.warning("App Server transport unavailable (%s)", exc.code)
            except Exception as exc:
                log.warning("App Server sync failed (%s); retrying", type(exc).__name__)
            finally:
                self.connected = False
                self.synchronized = False
                self.on_disconnect()
                for s in self.states.values():
                    s.attached = False
                    s.attach_retry = 0
                    s.pending_uncertain = bool(
                        s.pending_uncertain or s.pending or s.metadata.get("status", {}).get("activeFlags")
                    )
                    s.pending.clear()
                    s.approval_items.clear()
                    s.event_seq = 0
                self.changed()
                if self.rpc is not None:
                    await self.rpc.close()
                self.rpc = None
            if not retry or not self.reconnect:
                return
            await asyncio.sleep(delay + random.uniform(0, 0.5))
            delay = min(30, delay * 2)

    def ensure_connected(self) -> AppServer:
        if (
            not self.connected
            or not self.rpc
            or (isinstance(self.rpc, AppServer) and self.rpc.closed.is_set())
        ):
            raise Conflict("Codex 后台未连接，请稍后重试。")
        return self.rpc

    async def history(self, ident: str, cursor: str | None) -> dict:
        """Read-only pagination of one authorized live or stored thread."""
        scope = await self.read_scope(ident)
        rpc = self.ensure_connected()

        async def page(anchor: str | None, limit: int) -> dict:
            try:
                return await rpc.call(
                    "thread/turns/list",
                    {
                        "threadId": ident,
                        "cursor": anchor,
                        "limit": limit,
                        "itemsView": "full",
                        "sortDirection": "desc",
                    },
                )
            except RpcError as exc:
                if anchor is not None or not self.confirm_unmaterialized(scope, exc):
                    raise
                return {"data": [], "nextCursor": None}

        if cursor is None:
            # Rebase the first older page on today's newest turns, rather than a possibly stale
            # cursor from the initial attachment before additional live turns arrived.
            latest = await page(None, MAX_TURNS)
            entries = latest.get("data", [])
            next_cursor = latest.get("nextCursor")
            if next_cursor:
                older = await page(next_cursor, HISTORY_PAGE_SIZE)
                entries = entries + older.get("data", [])
                next_cursor = older.get("nextCursor")
        else:
            older = await page(cursor, HISTORY_PAGE_SIZE)
            entries, next_cursor = older.get("data", []), older.get("nextCursor")
        # Keep chronological order and tolerate a repeated anchor item.
        self.validate_read(scope)
        normalized = {turn["id"]: display_turn(turn) for turn in reversed(entries)}
        return {"turns": list(normalized.values()), "nextCursor": next_cursor}

    async def earlier_items(self, ident: str, turn_id: str, anchor: str | None, cursor: str | None):
        scope = await self.read_scope(ident)
        rpc = self.ensure_connected()
        params = {"threadId": ident, "turnId": turn_id, "sortDirection": "desc", "limit": 50}
        if cursor:
            params["cursor"] = cursor
        elif anchor:
            params["cursor"] = {"type": "item", "itemId": anchor}
        result = await rpc.call("thread/items/list", params)
        self.validate_read(scope)
        items = []
        for entry in reversed(result.get("data", [])):
            if entry.get("turnId") != turn_id:
                continue
            item = display_item(entry.get("item") or {}, entry)
            if item:
                if entry.get("outputDeferred"):
                    item["truncatedOutput"] = True
                items.append(budget_item(item, 50))
        return {"items": items, "nextCursor": result.get("nextCursor")}

    async def last_message_time(self, ident: str, *, archived: bool = False) -> dict:
        """Bounded timestamp-only history lookup; never attach or resume a thread."""
        scope = await self.read_scope(ident, archived=archived)
        if scope.live:
            known = scope.state.summary()["lastMessageAt"]
            if known is not None:
                return {"lastMessageAt": known}
        cursor = None
        seen = set()
        for _ in range(3):
            params = {"threadId": ident, "sortDirection": "desc", "limit": 20}
            if cursor:
                params["cursor"] = cursor
            result = await self.read_item_page(scope, params)
            self.validate_read(scope)
            for entry in result.get("data", []):
                item = entry.get("item") or {}
                if item.get("type") in CHAT_ITEM_TYPES and item_field(item, "text"):
                    return {"lastMessageAt": message_time(item, entry)}
            cursor = result.get("nextCursor")
            if not cursor or cursor in seen:
                break
            seen.add(cursor)
        return {"lastMessageAt": None}

    async def read_turn_timings(self, scope: ReadScope, turn_ids: set[str]) -> dict[str, dict]:
        """Fetch only native turn metadata for visible messages, without loading activity."""
        rpc = self.ensure_connected()
        found = {}
        cursor = None
        seen = set()
        # Metadata-only requests are bounded even for very old histories. Never
        # manufacture a completion time from an item or the browser clock.
        for _ in range(3):
            try:
                page = await rpc.call(
                    "thread/turns/list",
                    {
                        "threadId": scope.state.id,
                        "cursor": cursor,
                        "limit": 100,
                        "itemsView": "notLoaded",
                        "sortDirection": "desc",
                    },
                    timeout=3,
                )
            except (RpcError, TimeoutError):
                self.validate_read(scope)
                break
            self.validate_read(scope)
            for turn in page.get("data", [])[:100]:
                if turn.get("id") in turn_ids:
                    found[turn["id"]] = {
                        key: turn.get(key) for key in ("status", "startedAt", "completedAt", "durationMs")
                    }
            cursor = page.get("nextCursor")
            if turn_ids <= found.keys() or not cursor or cursor in seen:
                break
            seen.add(cursor)
        return found

    @staticmethod
    def completed_duration(turn: dict) -> int | None:
        if turn.get("status") != "completed":
            return None
        end, start, duration = turn.get("completedAt"), turn.get("startedAt"), turn.get("durationMs")
        if type(end) is not int or end <= 0:
            return None
        if type(duration) is int and duration >= 0:
            return duration
        if type(start) is int and 0 < start <= end:
            return (end - start) * 1000
        return None

    async def transcript(
        self,
        ident: str,
        cursor: str | None,
        limit: int = TRANSCRIPT_PAGE_SIZE,
        view: str = "all",
        turn_id: str | None = None,
        *,
        archived: bool = False,
    ) -> dict:
        """A bounded visible-item page across turns, using the official opaque item cursor."""
        scope = await self.read_scope(ident, archived=archived)
        state = scope.state
        entries = []
        seen_items = set()
        seen_cursors = {cursor} if cursor else set()
        activity_turns = set()
        next_cursor = cursor
        # Upstream also includes items that this UI does not render (e.g. reasoning).
        # Request only the remaining slots per call, so no visible item is lost at a page boundary.
        # Bound calls for histories dominated by unsupported item types.
        for _ in range(24 if view == "messages" else 12):
            result = await self.read_item_page(
                scope,
                {
                    "threadId": ident,
                    "cursor": next_cursor,
                    "limit": limit - len(entries),
                    "sortDirection": "desc",
                    **(
                        {"deferOutput": {"commandExecution": True, "mcpToolCall": True}}
                        if view == "messages" and turn_id
                        else {}
                    ),
                    **({"turnId": turn_id} if turn_id else {}),
                },
            )
            self.validate_read(scope)
            raw = result.get("data", [])
            if len(raw) > limit - len(entries):
                raise Conflict("后台返回的历史分页大小异常。")
            for entry in raw:
                entry_turn = entry.get("turnId")
                if not entry_turn or (turn_id and entry_turn != turn_id):
                    continue
                raw_item = entry.get("item") or {}
                typ = raw_item.get("type")
                if typ in ACTIVITY_ITEM_TYPES:
                    activity_turns.add(entry_turn)
                if view == "messages" and typ not in CHAT_ITEM_TYPES:
                    continue
                if view == "activity" and typ not in ACTIVITY_ITEM_TYPES:
                    continue
                item = display_item(raw_item, entry)
                if (
                    item is None
                    or (view == "messages" and not item.get("text"))
                    or (entry_turn, item["id"]) in seen_items
                ):
                    continue
                seen_items.add((entry_turn, item["id"]))
                if entry.get("outputDeferred"):
                    item["truncatedOutput"] = True
                entries.append((entry_turn, item))
            next_cursor = result.get("nextCursor")
            if next_cursor in seen_cursors:
                raise Conflict("历史记录分页游标未推进，请重新打开会话。")
            if len(entries) >= limit or not next_cursor:
                break
            seen_cursors.add(next_cursor)
        timings = {}
        if view == "messages" and turn_id is None:
            missing = {
                ident
                for ident, _ in entries
                if ident != state.active_turn and self.completed_duration(state.turns.get(ident, {})) is None
            }
            if missing:
                timings = await self.read_turn_timings(scope, missing)
        self.validate_read(scope)
        turns = {}
        for entry_turn, item in reversed(entries):
            cached = state.turns.get(entry_turn, {})
            native = (
                cached
                if self.completed_duration(cached) is not None or entry_turn == state.active_turn
                else timings.get(entry_turn, cached)
            )
            turn = turns.setdefault(
                entry_turn,
                {
                    "id": entry_turn,
                    "status": native.get("status") or "unknown",
                    "startedAt": native.get("startedAt"),
                    "completedAt": native.get("completedAt"),
                    "durationMs": self.completed_duration(native),
                    "actualModel": cached.get("actualModel"),
                    "items": [],
                    **(
                        {
                            "hasActivity": entry_turn in activity_turns or not cached or has_activity(cached),
                            "cachedActivityCount": sum(
                                i["type"] in ACTIVITY_ITEM_TYPES for i in cached.get("items", [])
                            )
                            if cached
                            else None,
                        }
                        if view == "messages"
                        else {}
                    ),
                },
            )
            # Live items may contain more recent streaming content than the stored history.
            latest = next((i for i in cached.get("items", []) if i["id"] == item["id"]), None)
            turn["items"].append(budget_item(merge_item_timing(item, latest) if latest else item, limit))
        page = {"turns": list(turns.values()), "nextCursor": next_cursor}
        if json_bytes(page) > TRANSCRIPT_PAGE_BYTES:
            raise Conflict("历史记录超出响应预算，请降低页大小。")
        return page

    async def turn_activity(
        self, ident: str, turn_id: str, cursor: str | None, limit: int, *, archived=False
    ) -> dict:
        page = await self.transcript(ident, cursor, limit, "activity", turn_id, archived=archived)
        return {
            "items": [item for turn in page["turns"] for item in turn["items"]],
            "nextCursor": page["nextCursor"],
        }

    async def item_content(
        self, ident: str, turn_id: str, item_id: str, field: str, offset: int, *, archived=False
    ):
        scope = await self.read_scope(ident, archived=archived)
        rpc = self.ensure_connected()
        result = await rpc.call(
            "thread/items/read", {"threadId": ident, "turnId": turn_id, "itemIds": [item_id]}
        )
        self.validate_read(scope)
        for entry in result.get("data", []):
            item = entry.get("item") or {}
            if entry.get("turnId") == turn_id and item.get("id") == item_id:
                text = item_field(item, field)
                if text is None:
                    raise KeyError(item_id)
                end = min(len(text), offset + MAX_TEXT)
                return {
                    "text": text[offset:end],
                    "nextOffset": end if end < len(text) else None,
                    "totalLength": len(text),
                }
        raise KeyError(item_id)

    async def send_message(
        self,
        ident: str,
        text: str,
        expected: str | None,
        operation_id: str | None = None,
        images: list[dict] | None = None,
        *,
        before_send: Callable[[], None] | None = None,
    ) -> dict:
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            if s.pending or s.pending_uncertain or not s.attached:
                raise Conflict("请先处理待交互请求。")
            epoch = self.epoch
            meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}))["thread"]
            if epoch != self.epoch or self.states.get(ident) is not s or s.pending or s.pending_uncertain:
                raise Conflict("会话状态已变化。")
            if (
                meta.get("id") != ident
                or not self.eligible(meta)
                or meta.get("canAcceptDirectInput") is not True
            ):
                raise Conflict("当前会话不接受直接输入。")
            status = meta.get("status", {}).get("type")
            if meta.get("status", {}).get("activeFlags"):
                raise Conflict("请先处理待交互请求。")
            if status == "idle" and expected is None:
                result = await rpc.call(
                    "turn/start",
                    {
                        "threadId": ident,
                        "input": [{"type": "text", "text": text}, *(images or [])],
                        "clientUserMessageId": operation_id or str(uuid4()),
                    },
                    **({"before_send": before_send} if before_send else {}),
                )
                s.absorb_turn(result["turn"])
                s.metadata["status"] = (
                    {"type": "active", "activeFlags": []}
                    if result["turn"].get("status") == "inProgress"
                    else s.metadata.get("status")
                )
            elif status == "active" and expected is not None and s.active_turn == expected:
                result = await rpc.call(
                    "turn/steer",
                    {
                        "threadId": ident,
                        "expectedTurnId": expected,
                        "input": [{"type": "text", "text": text}, *(images or [])],
                        "clientUserMessageId": operation_id or str(uuid4()),
                    },
                    **({"before_send": before_send} if before_send else {}),
                )
            else:
                raise Conflict("会话状态已变化，请刷新后再发送。")
            self.changed()
            return {"accepted": True}

    async def interrupt(
        self, ident: str, expected: str, *, before_send: Callable[[], None] | None = None
    ) -> None:
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            if (
                self.states.get(ident) is not s
                or not s.attached
                or s.pending_uncertain
                or s.active_turn != expected
            ):
                raise Conflict("当前任务已变化。")
            await rpc.call(
                "turn/interrupt",
                {"threadId": ident, "turnId": expected},
                **({"before_send": before_send} if before_send else {}),
            )

    def approval_recovery_candidates(self, s: ThreadState) -> list[tuple[Pending, str]]:
        if (
            not s.attached
            or s.pending_uncertain
            or not self.connected
            or not self.rpc
            or self.states.get(s.id) is not s
        ):
            return []
        # Limit per-read work and retry failed/unavailable reads with a cooldown.
        candidates = []
        for req in s.pending.values():
            p = req.params
            if (
                req.submitted
                or req.context_retry_at > monotonic()
                or req.public().get("contextIssue") != "missing"
                or p.get("threadId") != s.id
                or not isinstance(p.get("turnId"), str)
                or not p["turnId"]
                or not isinstance(p.get("itemId"), str)
                or not p["itemId"]
            ):
                continue
            if req.method == "item/fileChange/requestApproval":
                expected = "fileChange"
            elif (
                req.method == "item/commandExecution/requestApproval"
                and p.get("kind", "command") == "command"
                and p.get("approvalId") is None
                and p.get("networkApprovalContext") is None
                and isinstance(p.get("command"), str)
                and p.get("cwd") is None
            ):
                expected = "commandExecution"
            else:
                continue
            candidates.append((req, expected))
            if len(candidates) == 4:
                break

        return candidates

    async def recover_approval_contexts(self, s: ThreadState) -> None:
        """Read only the actual pending item's missing context, never a different command."""
        candidates = self.approval_recovery_candidates(s)
        if not candidates:
            return
        rpc = self.rpc
        epoch = self.epoch

        def current():
            return (
                self.epoch == epoch
                and self.connected
                and self.rpc is rpc
                and self.states.get(s.id) is s
                and s.attached
                and not s.pending_uncertain
            )

        for req, expected in candidates:
            if not current():
                raise Conflict("会话状态已变化。")
            if s.pending.get(req.key) is not req or req.submitted or req.context_retry_at > monotonic():
                continue
            p = req.params
            previous = req.item_context
            req.context_retry_at = monotonic() + 5
            try:
                result = await rpc.call(
                    "thread/items/read",
                    {"threadId": s.id, "turnId": p["turnId"], "itemIds": [p["itemId"]]},
                    timeout=2,
                )
            except (RpcError, TimeoutError, ConnectionError):
                if not current():
                    raise Conflict("会话状态已变化。") from None
                continue
            if not current():
                raise Conflict("会话状态已变化。")
            if s.pending.get(req.key) is not req or req.submitted or req.item_context is not previous:
                continue
            matching = [
                entry["item"]
                for entry in result.get("data", [])
                if entry.get("turnId") == p["turnId"]
                and isinstance(entry.get("item"), dict)
                and entry["item"].get("id") == p["itemId"]
                and entry["item"].get("type") == expected
            ]
            if len(matching) == 1:
                context = approval_item(matching[0])
                if context is not None:
                    req.item_context = context
                    if req.public().get("contextIssue") != "missing":
                        self.changed()

    async def _answer_async_question(
        self,
        s: ThreadState,
        req: AsyncQuestion,
        choice: str | None,
        answers: dict[str, list[str]] | None,
        operation_id: str | None,
        *,
        before_send: Callable[[], None] | None,
    ) -> None:
        # Caller holds the thread lock. This is normal user input, not an
        # App Server request response. Read and recheck the existing target.
        rpc = self.ensure_connected()
        epoch = self.epoch
        ident = s.id
        if choice is not None or req.submitted:
            raise Conflict("请选择或输入有效的提问答案。")
        try:
            text = req.reply_text(answers)
        except ValueError as exc:
            raise Conflict(str(exc)) from None
        ids = tuple(q["id"] for q in req.questions)
        expected = s.active_turn

        def check():
            if (
                self.epoch != epoch
                or self.rpc is not rpc
                or self.states.get(ident) is not s
                or s.async_pending.get(req.key) is not req
                or req.submitted
                or tuple(q["id"] for q in req.questions) != ids
                or s.pending
                or s.pending_uncertain
                or not s.attached
                or s.active_turn != expected
                or (s.metadata.get("status") or {}).get("activeFlags")
            ):
                raise Conflict("问题或会话状态已变化，请核对后重试。")

        check()
        meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}))["thread"]
        check()
        status = meta.get("status") or {}
        if (
            meta.get("id") != ident
            or not self.eligible(meta)
            or meta.get("canAcceptDirectInput") is not True
            or status.get("activeFlags")
        ):
            raise Conflict("会话暂不接受直接输入，请先处理阻塞交互。")
        params = {
            "threadId": ident,
            "input": [{"type": "text", "text": text}],
            "clientUserMessageId": operation_id or str(uuid4()),
        }
        if status.get("type") == "idle" and expected is None:
            method = "turn/start"
        elif status.get("type") == "active" and expected:
            method = "turn/steer"
            params["expectedTurnId"] = expected
        else:
            raise Conflict("会话状态已变化，请刷新后回答。")
        claimed = False

        def claim():
            nonlocal claimed
            check()
            if before_send:
                before_send()
            if self.claim_interaction:
                self.claim_interaction(ident, req, operation_id)
            req.submitted = True
            req.operation_id = operation_id
            claimed = True
            self.changed()

        try:
            result = await rpc.call(method, params, before_send=claim)
        except RpcError:
            # A definitive upstream rejection may be corrected manually.
            if s.async_pending.get(req.key) is req:
                req.submitted = False
                req.operation_id = None
                self.changed()
            raise
        except Exception:
            if claimed:
                raise UncertainOperation("答案送达状态未知，请在原终端核对。") from None
            raise
        # Admission of ordinary input is confirmation (the agent can continue
        # independently), and the native reply is also replayed by other clients.
        for qid in ids:
            s.answered_questions[qid] = None
        s.async_pending.pop(req.key, None)
        if method == "turn/start" and self.states.get(ident) is s and self.epoch == epoch:
            s.absorb_turn(result["turn"])
            if result["turn"].get("status") == "inProgress":
                s.metadata["status"] = {"type": "active", "activeFlags": []}
        if operation_id:
            self.on_resolved(operation_id)
        self.changed()

    async def answer(
        self,
        ident: str,
        key: str,
        choice: str | None,
        answers: dict[str, list[str]] | None,
        operation_id: str | None = None,
        *,
        before_send: Callable[[], None] | None = None,
    ) -> None:
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            req = s.pending.get(key)
            if req is None:
                async_request = s.async_pending.get(key)
                if async_request is None:
                    raise Conflict("该请求已处理或已过期。")
                await self._answer_async_question(
                    s,
                    async_request,
                    choice,
                    answers,
                    operation_id,
                    before_send=before_send,
                )
                return
            if self.states.get(ident) is not s or s.pending_uncertain or not s.attached:
                raise Conflict("会话正在重新同步，请稍后核对。")
            public = next(x for x in s.public_pending() if x["key"] == key)
            if choice is not None and choice not in public["options"]:
                raise Conflict("审批内容不完整或选项不可用，请在原终端处理。")
            payload = req.response(choice, answers)
            epoch = self.epoch
            committed = False

            def claim():
                nonlocal committed
                # A terminal client may resolve the request while this client
                # waits for the transport's send lock. Recheck at that boundary.
                if (
                    self.epoch != epoch
                    or self.rpc is not rpc
                    or self.states.get(ident) is not s
                    or s.pending.get(key) is not req
                    or req.submitted
                    or s.pending_uncertain
                    or not s.attached
                ):
                    raise Conflict("该请求已处理或会话正在重新同步。")
                if (
                    choice is not None
                    and choice
                    not in next(item for item in s.public_pending() if item["key"] == key)["options"]
                ):
                    raise Conflict("审批内容不完整或选项不可用，请在原终端处理。")
                if before_send:
                    before_send()
                if self.claim_interaction:
                    self.claim_interaction(ident, req, operation_id)
                req.operation_id = operation_id
                req.submitted = True
                committed = True
                self.changed()

            try:
                await rpc.respond(req.request_id, payload, before_send=claim)
            except Exception:
                if not committed:
                    raise
                # Never automatically retry a potentially delivered decision.
                raise UncertainOperation("响应发送状态未知，请等待重新连接或在终端核对。")
