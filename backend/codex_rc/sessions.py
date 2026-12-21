from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable
import logging
import random
from dataclasses import dataclass
from time import monotonic, time
from uuid import uuid4

from .rpc import AppServer, RpcError
from . import session_commands, session_scan
from .child_approvals import ChildApprovals
from .session_history import SessionHistory
from .session_scan import (
    InvalidNativeResponse,
    ScanHealth,
    page_data,
    read_thread,
    thread_metadata,
    valid_id,
    valid_status,
)
from .transport import AppServerTransport, TransportFailure
from .domain import (
    MAX_TURNS,
    approval_item,
    CHAT_ITEM_TYPES,
    APPROVALS,
    QUESTION,
    PERMISSION,
    Conflict,
    UncertainOperation,
    Pending,
    ThreadState,
    trim,
    item_field,
    item_timing,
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

SCAN_TIMEOUT = 20
SCAN_FRESH_SECONDS = 30
STALE_HINT_SECONDS = 30

RESUME_METADATA_EVENTS = frozenset(
    {
        "thread/status/changed",
        "thread/name/updated",
        "thread/settings/updated",
        "thread/tokenUsage/updated",
        "model/rerouted",
    }
)


@dataclass(frozen=True)
class ReadScope:
    state: ThreadState
    epoch: str
    removed_at: int
    live: bool


class SessionManager:
    def __init__(
        self,
        allowlist: frozenset[str] = frozenset(),
        *,
        transport_factory: Callable[[], AppServerTransport] | None = None,
        reconnect: bool = True,
    ):
        self.history = SessionHistory(self)
        self.transport_factory = transport_factory
        self.reconnect = reconnect
        self.allowlist = allowlist
        self.states: dict[str, ThreadState] = {}
        self.child_approvals = ChildApprovals()
        self.rpc: AppServer | None = None
        self.connected = False
        self.revision = 0
        self.watchers: set[asyncio.Queue] = set()
        self.task: asyncio.Task | None = None
        self.scan_lock = asyncio.Lock()
        self.scan_wakeup = asyncio.Event()
        self.scan_health = ScanHealth()
        self.observations = Counter()
        self._scan_expiry: asyncio.TimerHandle | None = None
        self._hint_expiry: asyncio.TimerHandle | None = None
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
        self.on_notice = lambda *args: None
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
                    if s.stale_until is None
                    and s.metadata.get("status", {}).get("type") != "notLoaded"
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
            or s.stale_until is not None
            or not self.allowed(ident)
            or (self.connected and ident not in self.verified and isinstance(self.rpc, AppServer))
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
                thread_metadata(item)
                for item in page_data(result)[0]
                if isinstance(item, dict) and item.get("id") == ident
            ),
            None,
        )
        if meta is None or not self.eligible(meta) or meta.get("ephemeral"):
            raise KeyError(ident)
        # Catalogue membership alone is never permission to send inputs or approve.
        readonly = dict(meta, status={"type": "notLoaded"}, canAcceptDirectInput=False)
        return ReadScope(ThreadState(ident, readonly), epoch, removed, False)

    def validate_read(self, scope: ReadScope) -> None:
        if (
            scope.epoch != self.epoch
            or scope.removed_at != self.removed_at.get(scope.state.id, 0)
            or (
                scope.live
                and (
                    self.states.get(scope.state.id) is not scope.state or scope.state.stale_until is not None
                )
            )
        ):
            raise Conflict("会话状态已变化。")

    def attachment_pending(self, scope: ReadScope) -> bool:
        """A display hint for a separately confirmed loaded row, never write authority."""
        if scope.state.attached:
            return False
        if scope.live:
            # A scan verifies its roots first and attaches them serially.
            return scope.state.buffer is not None or (self.scan_lock.locked() and not scope.state.attach_note)
        # A read-only lookup can race the next scan. Once the retry budget
        # is exhausted the user must still be able to request manual recovery.
        return not self.scan_health.degraded and (
            self.scan_health.stale or self.scan_lock.locked() or scope.state.id in self.verified
        )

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

    def invalidate_account(self, epoch: str) -> bool:
        """Retire a verified connection on a positive account mismatch."""
        if self.epoch != epoch or not self.synchronized:
            return False
        self.connected = False
        self._account_changed()
        return True

    def _account_changed(self):
        self.scan_wakeup.set()
        self.epoch = str(uuid4())
        self.synchronized = False
        self.reset_scan()
        self.on_disconnect()
        self.changed()

    def event(self, msg: dict, seq: int) -> None:
        # The reader supplies a monotone transport sequence including RPC
        # results. Gaps between notifications are normal, duplicates are not.
        if seq <= self.last_seq:
            return
        self.last_seq = seq
        if msg["method"] not in (
            "item/agentMessage/delta",
            "item/plan/delta",
            "item/commandExecution/outputDelta",
        ):
            self.last_control_seq = max(self.last_control_seq, seq)
        p = msg.get("params") or {}
        if msg["method"] == "account/rateLimits/updated":
            self.usage_revision += 1
            self.changed()
            return
        if msg["method"] == "account/updated":
            # The native server may announce its account while initializing.
            # A published Central connection must retire its old identity.
            if self.synchronized and not self.reconnect:
                self.invalidate_account(self.epoch)
            else:
                self._account_changed()
            return
        ident = p.get("threadId") or p.get("thread", {}).get("id")
        if not valid_id(ident) or not self.allowed(ident):
            return
        if "id" in msg and p.get("threadId") != ident:
            return
        if msg["method"] == "thread/status/changed" and not valid_status(p.get("status")):
            self.scan_wakeup.set()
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
        s = self.states.get(ident)
        if msg["method"] in ("thread/closed", "thread/archived", "thread/deleted") or (
            msg["method"] == "thread/status/changed" and p.get("status", {}).get("type") == "notLoaded"
        ):
            self.child_approvals.closed(self, ident)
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
        if s is not None:
            s.event_seq = max(s.event_seq, seq)
        if msg["method"] == "serverRequest/resolved" and "id" not in msg:
            if p.get("threadId") != ident:
                return
            path = self.child_approvals.paths.get(ident, ())
            if path:
                s = self.states.get(path[-1])
            if s is None:
                return
            if path and type(p.get("requestId")) in (str, int):
                self.child_approvals.clear_hint(self, s, ident)
            request = s.resolve(p.get("requestId"), path=path)
            if request is None:
                return
            self.observations["resolvedRequests"] += 1
            if request.submitted and request.operation_id:
                self.on_resolved(request.operation_id)
        elif s is None:
            self.child_approvals.event(self, ident, msg)
            return
        elif s.buffer is not None and "id" not in msg:
            s.buffer.append((msg, seq))
        else:
            before = len(s.pending)
            s.apply(msg)
            if "id" in msg:
                for r in s.pending.values():
                    if r.request_id == msg["id"] and not r.approval_path:
                        self.on_notice(ident, "question" if r.method == QUESTION else "approval", r.key)
                        break
            elif msg["method"] == "turn/completed":
                turn = p.get("turn") or {}
                status = turn.get("status")
                if status in ("completed", "failed"):
                    self.on_notice(ident, "failure" if status == "failed" else "complete", turn.get("id"))
            elif msg["method"] == "item/completed" and s.async_pending:
                for card in s.async_pending.values():
                    if card.item_id == p.get("item", {}).get("id"):
                        self.on_notice(ident, "question", card.key)
            if s.buffer is not None and len(s.pending) > before:
                self.observations["pendingDuringAttach"] += 1
        self.changed()

    async def attach(
        self, s: ThreadState, *, strict: bool = False, before_send: Callable[[], None] | None = None
    ) -> None:
        rpc, epoch = self.rpc, self.epoch
        if (
            not rpc
            or self.states.get(s.id) is not s
            or s.stale_until is not None
            or s.attached
            or monotonic() < s.attach_retry
        ):
            return
        s.attach_retry = monotonic() + 5
        buffered = s.buffer = []

        def current():
            return (
                self.rpc is rpc
                and self.epoch == epoch
                and self.states.get(s.id) is s
                and s.stale_until is None
                and s.buffer is buffered
            )

        def authorize():
            if not current() or s.id not in self.verified or not self.allowed(s.id):
                raise Conflict("会话状态已变化。")
            if before_send:
                before_send()

        try:
            # No model, cwd, sandbox or approval overrides.
            result, resume_sequence = await rpc.request(
                "thread/resume",
                {
                    "threadId": s.id,
                    "excludeTurns": True,
                    "initialTurnsPage": {"limit": MAX_TURNS, "itemsView": "full", "sortDirection": "desc"},
                },
                **({"before_send": authorize} if isinstance(rpc, AppServer) or before_send else {}),
            )
            if not current():
                return
            meta = read_thread(result, s.id)
            if not self.eligible(meta) or meta.get("ephemeral") or meta["status"]["type"] == "notLoaded":
                raise Conflict("Codex 返回的会话 ID 不匹配，请刷新核对。")
            s.update_metadata(meta)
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
            turns_sequence = resume_sequence
            if page is None:
                try:
                    page, turns_sequence = await rpc.request(
                        "thread/turns/list",
                        {"threadId": s.id, "limit": MAX_TURNS, "itemsView": "full", "sortDirection": "desc"},
                    )
                except RpcError as exc:
                    if exc.reason != "history_not_materialized" or not self.empty_live_thread(s):
                        raise
                    # Resume itself succeeded; the blank thread has no turns yet.
                    page = {"data": [], "nextCursor": None}
            if not current():
                return
            turns, _ = page_data(page)
            if any(
                not isinstance(turn, dict)
                or not valid_id(turn.get("id"))
                or not isinstance(turn.get("items", []), list)
                or not all(isinstance(item, dict) for item in turn.get("items", []))
                for turn in turns
            ):
                raise InvalidNativeResponse()
            # Turn snapshots can omit per-item timestamps. Read only the latest
            # message and latest user item (which may be a steer) for exact times.
            newest = [
                (turn["id"], item)
                for turn in turns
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
                    timing = await rpc.call(
                        "thread/items/read", {"threadId": s.id, "turnId": turn_id, "itemIds": list(items)}
                    )
                    for entry in timing.get("data", []):
                        ident = (entry.get("item") or {}).get("id")
                        if entry.get("turnId") == turn_id and ident in items:
                            items[ident].update(item_timing(entry))
                except RpcError:
                    # Older versions may not supply individual message timing.
                    pass
            if not current():
                return
            s.hydrate(page)
            s.reconcile_file_changes(buffered, turns_sequence, turns)
            s.pending_uncertain = False
            s.attached = True
            self.observations["nativeAttachments"] += 1
            s.attach_note = ""
            # A fallback turns page supersedes earlier turn events, but it
            # carries no thread metadata. Approvals are handled live in event().
            for msg, seq in buffered:
                sequence = resume_sequence if msg["method"] in RESUME_METADATA_EVENTS else turns_sequence
                if seq > sequence:
                    s.apply(msg)
        except RpcError:
            # New threads may not have a persisted rollout yet. Keep discovery and retry without changing them.
            if current():
                s.attach_note = "尚未能订阅实时记录；新会话首次消息落盘后会自动重试。"
                for msg, _ in buffered:
                    s.apply(msg)
            if strict:
                raise
        finally:
            changed = current()
            if s.buffer is buffered:
                s.buffer = None
            if changed:
                self.changed()

    def reset_scan(self):
        for handle in (self._scan_expiry, self._hint_expiry):
            if handle:
                handle.cancel()
        self._scan_expiry = self._hint_expiry = None
        self.scan_health = ScanHealth()
        self.verified.clear()
        self.created_here.clear()
        self.child_approvals = ChildApprovals()
        self.states.clear()
        self.removed_at.clear()

    def _expire_hints(self):
        self._hint_expiry = None
        now = monotonic()
        changed = False
        for ident, state in list(self.states.items()):
            if state.stale_until is not None and state.stale_until <= now:
                self.child_approvals.closed(self, ident)
                self.states.pop(ident)
                self.created_here.discard(ident)
                changed = True
        if changed:
            self.catalog_changed()
        self._schedule_hint_expiry()

    def _schedule_hint_expiry(self):
        if self._hint_expiry:
            self._hint_expiry.cancel()
            self._hint_expiry = None
        deadline = min(
            (s.stale_until for s in self.states.values() if s.stale_until is not None), default=None
        )
        if deadline is not None:
            self._hint_expiry = asyncio.get_running_loop().call_later(
                max(0, deadline - monotonic()), self._expire_hints
            )

    def _quarantine(self, ids):
        # Keep just enough continuity to recognize an in-flight native resolution
        # while this exact transport is alive. No stale state authorizes a read,
        # subscription or response, and retries never extend its lifetime.
        deadline = monotonic() + STALE_HINT_SECONDS
        for ident in ids:
            self.verified.discard(ident)
            state = self.states.get(ident)
            if state and state.stale_until is None:
                state.stale_until = deadline
        self._schedule_hint_expiry()

    def _expire_snapshot(self):
        self._scan_expiry = None
        if not self.scan_health.stale:
            self.scan_health.stale_since = time()
            self.scan_health.error = "expired"
        self._quarantine(self.states)
        self.catalog_changed()

    def scan_failed(self, code):
        self.scan_health.failed(code)
        self._quarantine(self.states)
        self.catalog_changed()

    async def refresh(self, verify=None) -> dict:
        return await session_scan.refresh(
            self, verify, timeout=SCAN_TIMEOUT, fresh_seconds=SCAN_FRESH_SECONDS
        )

    async def scan(self, *, verify=None) -> dict:
        return await session_scan.scan(self, verify=verify, timeout=SCAN_TIMEOUT)

    def saved_params(self, cursor: str | None = None, search: str = "", ident: str | None = None) -> dict:
        return self.history.saved_params(cursor, search, ident)

    async def saved_threads(
        self,
        cursor: str | None,
        search: str,
        archived: bool = False,
        *,
        catalog: bool = False,
        catalog_limit: int = 100,
    ) -> dict:
        return await self.history.saved_threads(
            cursor, search, archived, catalog=catalog, catalog_limit=catalog_limit
        )

    async def resume_saved(self, ident: str, *, before_send: Callable[[], None] | None = None) -> dict:
        return await session_scan.resume_saved(self, ident, before_send=before_send)

    def _new_rpc(self) -> AppServer:
        def receive(msg: dict, seq: int) -> None:
            if self.rpc is rpc:
                self.event(msg, seq)

        rpc = AppServer(self.transport_factory(), receive)
        return rpc

    async def run(self) -> None:
        if self.transport_factory is None:
            raise RuntimeError("An explicit transport is required.")
        delay = 1.0
        while True:
            self.epoch = str(uuid4())
            self.last_seq = 0
            self.last_control_seq = 0
            self.reset_scan()
            self.synchronized = False
            self.rpc = None
            retry = True
            try:
                self.rpc = self._new_rpc()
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
                for handle in (self._scan_expiry, self._hint_expiry):
                    if handle:
                        handle.cancel()
                self.on_disconnect()
                self.child_approvals = ChildApprovals()
                for s in self.states.values():
                    s.attached = False
                    s.attach_retry = 0
                    s.pending_uncertain = bool(
                        s.pending_uncertain or s.pending or s.metadata.get("status", {}).get("activeFlags")
                    )
                    s.pending.clear()
                    s.waiting_children.clear()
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

    async def send_message(
        self,
        ident: str,
        text: str,
        expected: str | None,
        operation_id: str | None = None,
        images: list[dict] | None = None,
        *,
        files: list[dict] | None = None,
        before_send: Callable[[], None] | None = None,
    ) -> dict:
        return await session_commands.send_message(
            self,
            ident,
            text,
            expected,
            operation_id,
            images,
            files=files,
            before_send=before_send,
        )

    async def interrupt(
        self, ident: str, expected: str, *, before_send: Callable[[], None] | None = None
    ) -> None:
        return await session_commands.interrupt(self, ident, expected, before_send=before_send)

    def approval_recovery_candidates(self, s: ThreadState) -> list[tuple[Pending, str]]:
        if (
            not s.attached
            or s.stale_until is not None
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
                or (req.item_context or {}).get("invalid")
                or req.public().get("contextIssue") != "missing"
                or not req.belongs_to(s.id)
                or (req.approval_path and not self.child_approvals.current(self, req.approval_path))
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
                and s.stale_until is None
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
                    {"threadId": p["threadId"], "turnId": p["turnId"], "itemIds": [p["itemId"]]},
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
        return await session_commands.answer(
            self, ident, key, choice, answers, operation_id, before_send=before_send
        )
