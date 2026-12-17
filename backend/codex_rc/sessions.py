from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable
import logging
import random
from dataclasses import dataclass
from time import monotonic, time
from uuid import UUID, uuid4

from .rpc import AppServer, RpcError
from .child_approvals import ChildApprovals
from .session_history import SessionHistory
from .session_scan import (
    InvalidNativeResponse,
    ScanHealth,
    catalog_page,
    discover,
    page_data,
    read_thread,
    thread_metadata,
    valid_id,
    valid_status,
)
from .async_questions import AsyncQuestion
from .transport import AppServerTransport, TransportFailure
from .domain import (
    MAX_TURNS,
    approval_item,
    CHAT_ITEM_TYPES,
    SAVED_PAGE_SIZE,
    SAVED_SOURCES,
    APPROVALS,
    QUESTION,
    PERMISSION,
    Conflict,
    UncertainOperation,
    Pending,
    ThreadFacts,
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
        rpc = self.ensure_connected()
        replay_deadline = monotonic() + SCAN_TIMEOUT - 1
        previous = dict(self.states)
        epoch = self.epoch
        starting_seq = self.last_seq

        def current():
            if self.epoch != epoch or self.rpc is not rpc or not self.connected:
                raise Conflict("账户或连接已变化。")

        snapshot = await discover(self, rpc, current)
        current()
        if verify:
            verify()

        # Publish in one event-loop turn. A close after the initial list wins
        # over even a late read. Preserve unrelated local creates and replacements.
        changed = False
        self.created_here.difference_update(snapshot.materialized)
        for ident, state in previous.items():
            if (
                ident not in snapshot.threads
                and ident not in snapshot.unreadable
                and self.states.get(ident) is state
            ):
                self.states.pop(ident)
                self.verified.discard(ident)
                self.created_here.discard(ident)
                changed = True
        if snapshot.unreadable:
            self._quarantine(snapshot.unreadable)
        candidates = []
        for ident, (meta, barrier) in snapshot.threads.items():
            state = self.states.get(ident)
            if self.removed_at.get(ident, 0) > starting_seq or state is not previous.get(ident):
                continue
            if not self.allowed(ident):
                continue
            if state is None:
                state = self.states[ident] = ThreadState(ident, meta)
                changed = True
            elif state.metadata != meta and state.event_seq <= barrier:
                state.update_metadata(meta)
                changed = True
            if state.stale_until is not None:
                state.stale_until = None
                changed = True
            self.verified.add(ident)
            if not state.attached:
                candidates.append(state)
        if self.child_approvals.reconcile(self, snapshot, starting_seq):
            changed = True
        if changed:
            self.catalog_changed()

        # Only this scan's current-account, loaded and individually read roots
        # may be attached. Recheck after waiting for the RPC send lock as well.
        for state in candidates:
            current()
            if self.states.get(state.id) is not state or state.id not in self.verified:
                continue

            try:
                await self.attach(state, before_send=verify)
            except (InvalidNativeResponse, Conflict):
                current()
                if self.states.get(state.id) is state:
                    snapshot.malformed = True
                    self._quarantine([state.id])
            if self.states.get(state.id) is state and not state.attached:
                snapshot.unreadable.add(state.id)

        def check_replay():
            current()
            if verify:
                verify()

        if snapshot.waiting_children:
            await self.child_approvals.replay(self, snapshot.waiting_children, check_replay, replay_deadline)
        current()
        if verify:
            verify()
        if not self.synchronized:
            self.synchronized = True
            self.changed()
        if self._scan_expiry:
            self._scan_expiry.cancel()
        self._scan_expiry = asyncio.get_running_loop().call_later(SCAN_FRESH_SECONDS, self._expire_snapshot)
        self._schedule_hint_expiry()
        health = self.scan_health
        if snapshot.unreadable:
            health.failed("invalid_response" if snapshot.malformed else "partial")
            self.catalog_changed()
        else:
            was_stale = health.stale
            if health.failures:
                self.observations["scanRecoveries"] += 1
            health.succeeded()
            if was_stale or candidates:
                self.catalog_changed()
        return {
            "total": len(self.verified),
            "added": len(self.verified - set(previous)),
            "removed": len(set(previous) - set(self.states)),
            "unreadable": len(snapshot.unreadable),
        }

    async def scan(self, *, verify=None) -> dict:
        """Serialize workbench and on-demand scans against the same connection."""
        async with self.scan_lock:
            epoch = self.epoch
            if verify:
                verify()
            try:
                async with asyncio.timeout(SCAN_TIMEOUT):
                    return await self.refresh(verify)
            except (PermissionError, KeyError, Conflict):
                raise
            except Exception as exc:
                if self.epoch == epoch:
                    code = "internal"
                    for kind, category in (
                        (InvalidNativeResponse, "invalid_response"),
                        (TimeoutError, "timeout"),
                        (RpcError, "rpc_error"),
                        (ConnectionError, "transport"),
                    ):
                        if isinstance(exc, kind):
                            code = category
                            break
                    self.scan_failed(code)
                if isinstance(exc, (TimeoutError, RpcError, ConnectionError)):
                    raise
                raise InvalidNativeResponse() from None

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
        self,
        cursor: str | None,
        search: str,
        archived: bool = False,
        *,
        catalog: bool = False,
        catalog_limit: int = 100,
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
            params.update(sortKey="recency_at", useStateDbOnly=True, limit=catalog_limit)
        epoch = self.epoch
        result = await rpc.call("thread/list", params)
        if epoch != self.epoch:
            raise Conflict("账户或连接已变化。")
        threads = []
        rows, next_cursor = catalog_page(result, {cursor} if cursor else set())
        for meta in rows:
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
        return {"threads": threads, "nextCursor": next_cursor}

    async def resume_saved(self, ident: str, *, before_send: Callable[[], None] | None = None) -> dict:
        """Explicitly wake one saved thread, with no new turn or execution-policy overrides."""
        if not self.allowed(ident):
            raise KeyError(ident)
        async with self.scan_lock:
            rpc = self.ensure_connected()
            existing = self.states.get(ident)
            if existing and existing.stale_until is not None:
                raise Conflict("会话待核验，请先重新扫描。")
            # Revalidate membership of this ID in the current account's non-archived saved threads.
            epoch = self.epoch
            result = await rpc.call("thread/list", self.saved_params(ident=ident))
            if epoch != self.epoch or self.states.get(ident) is not existing:
                raise Conflict("账户或连接已变化。")
            meta = next(
                (
                    t
                    for t in catalog_page(result)[0]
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
                    self.verified.discard(ident)
                    self.changed()
                raise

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
        s = self.require(ident)
        async with s.lock:
            rpc = self.ensure_connected()
            facts = s.facts()
            if facts.pending_or_uncertain or not facts.attached:
                raise Conflict("请先处理待交互请求。")
            epoch = self.epoch
            meta = read_thread(
                await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}), ident
            )
            facts = s.facts()
            if epoch != self.epoch or self.states.get(ident) is not s or facts.pending_or_uncertain:
                raise Conflict("会话状态已变化。")
            native = ThreadFacts.observe(meta)
            if meta.get("id") != ident or not self.eligible(meta) or not native.can_accept_direct_input:
                raise Conflict("当前会话不接受直接输入。")
            if native.flags:
                raise Conflict("请先处理待交互请求。")

            def claim():
                facts = s.facts()
                if (
                    self.epoch != epoch
                    or self.rpc is not rpc
                    or self.states.get(ident) is not s
                    or not self.allowed(ident)
                    or not facts.attached
                    or facts.pending_or_uncertain
                    or facts.active_turn != expected
                ):
                    raise Conflict("会话状态已变化。")
                if before_send:
                    before_send()

            guard = {"before_send": claim} if isinstance(rpc, AppServer) or before_send else {}
            inputs = [{"type": "text", "text": text}] if text else []
            inputs.extend(files or [])
            inputs.extend(images or [])
            if native.status == "idle" and expected is None:
                result = await rpc.call(
                    "turn/start",
                    {
                        "threadId": ident,
                        "input": inputs,
                        "clientUserMessageId": operation_id or str(uuid4()),
                    },
                    **guard,
                )
                s.absorb_turn(result["turn"])
                s.metadata["status"] = (
                    {"type": "active", "activeFlags": []}
                    if result["turn"].get("status") == "inProgress"
                    else s.metadata.get("status")
                )
            elif native.status == "active" and expected is not None and facts.active_turn == expected:
                result = await rpc.call(
                    "turn/steer",
                    {
                        "threadId": ident,
                        "expectedTurnId": expected,
                        "input": inputs,
                        "clientUserMessageId": operation_id or str(uuid4()),
                    },
                    **guard,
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
            epoch = self.epoch

            def check():
                facts = s.facts()
                if (
                    self.epoch != epoch
                    or self.rpc is not rpc
                    or self.states.get(ident) is not s
                    or not self.allowed(ident)
                    or not facts.attached
                    or facts.pending_uncertain
                    or facts.active_turn != expected
                ):
                    raise Conflict("当前任务已变化。")

            def claim():
                check()
                if before_send:
                    before_send()

            check()
            await rpc.call(
                "turn/interrupt",
                {"threadId": ident, "turnId": expected},
                **({"before_send": claim} if isinstance(rpc, AppServer) or before_send else {}),
            )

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
        question_id = req.question["id"]
        expected = s.active_turn

        def check():
            facts = s.facts()
            if (
                self.epoch != epoch
                or self.rpc is not rpc
                or self.states.get(ident) is not s
                or s.async_pending.get(req.key) is not req
                or req.submitted
                or req.question["id"] != question_id
                or facts.blocking_attention
                or not facts.attached
                or facts.active_turn != expected
            ):
                raise Conflict("问题或会话状态已变化，请核对后重试。")

        check()
        meta = (await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}))["thread"]
        check()
        native = ThreadFacts.observe(meta)
        if (
            meta.get("id") != ident
            or not self.eligible(meta)
            or not native.can_accept_direct_input
            or native.flags
        ):
            raise Conflict("会话暂不接受直接输入，请先处理阻塞交互。")
        params = {
            "threadId": ident,
            "input": [{"type": "text", "text": text}],
            "clientUserMessageId": operation_id or str(uuid4()),
        }
        if native.status == "idle" and expected is None:
            method = "turn/start"
        elif native.status == "active" and expected:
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
        if (
            self.epoch != epoch
            or self.rpc is not rpc
            or self.states.get(ident) is not s
            or (s.async_pending.get(req.key) is not req and question_id not in s.answered_questions)
        ):
            raise UncertainOperation("问题或会话已变化，请核对答案送达状态。")
        s.answered_questions[question_id] = None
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
            if self.states.get(ident) is not s or s.facts().pending_uncertain or not s.attached:
                raise Conflict("会话正在重新同步，请稍后核对。")
            public = next(x for x in s.public_pending() if x["key"] == key)
            if choice is not None and choice not in public["options"]:
                raise Conflict("审批内容不完整或选项不可用，请在原终端处理。")
            payload = req.response(choice, answers)
            epoch = self.epoch
            committed = False
            if req.approval_path:
                await self.child_approvals.verify_dispatch(self, req.approval_path)

            def claim():
                nonlocal committed
                # A terminal client may resolve the request while this client
                # waits for the transport's send lock. Recheck at that boundary.
                if (
                    self.epoch != epoch
                    or self.rpc is not rpc
                    or self.states.get(ident) is not s
                    or not self.allowed(ident)
                    or s.pending.get(key) is not req
                    or (req.approval_path and not self.child_approvals.current(self, req.approval_path))
                    or req.submitted
                    or s.facts().pending_uncertain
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
