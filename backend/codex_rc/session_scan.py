"""Read and validate a complete, current-account loaded-thread projection."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic, time
from typing import TYPE_CHECKING

from .domain import (
    SAVED_SOURCES,
    Conflict,
    ThreadState,
)
from .rpc import RpcError

if TYPE_CHECKING:
    from .sessions import SessionManager


SPAWN_SOURCE = "subAgentThreadSpawn"


class InvalidNativeResponse(ConnectionError):
    """A malformed success is never evidence of a thread disappearing."""


@dataclass
class ScanHealth:
    """Per-connection health. Only wall-clock timestamps cross the API boundary."""

    last_success: float | None = None
    stale_since: float | None = None
    failures: int = 0
    error: str | None = None
    retry_at: float | None = None
    degraded: bool = False
    failed_at: float = 0

    @property
    def stale(self):
        return self.last_success is None or self.stale_since is not None

    def failed(self, code):
        if self.stale_since is None:
            self.stale_since = time()
        self.failed_at = monotonic()
        self.failures += 1
        self.error = code
        self.retry_at = None

    def succeeded(self):
        self.last_success = time()
        self.stale_since = self.error = self.retry_at = None
        self.failures = 0
        self.degraded = False

    def view(self, epoch):
        return {
            "epoch": epoch,
            "lastSuccessAt": self.last_success,
            "stale": self.stale,
            "staleSince": self.stale_since,
            "consecutiveFailures": self.failures,
            "errorCode": self.error,
            "nextRetryAt": self.retry_at,
            "degraded": self.degraded,
        }


def valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and value.strip() == value


def valid_status(status):
    if not isinstance(status, dict) or status.get("type") not in (
        "active",
        "idle",
        "notLoaded",
        "systemError",
    ):
        return False
    flags = status.get("activeFlags", [])
    return isinstance(flags, list) and all(isinstance(flag, str) and flag for flag in flags)


def thread_metadata(value):
    """Check fields used for membership, liveness, and the public summary."""
    if not isinstance(value, dict) or not valid_id(value.get("id")) or not valid_status(value.get("status")):
        raise InvalidNativeResponse()
    source = value.get("source")
    if source not in SAVED_SOURCES and not (
        isinstance(source, dict) and ("subAgent" in source or isinstance(source.get("custom"), str))
    ):
        raise InvalidNativeResponse()
    if type(value.get("ephemeral", False)) is not bool:
        raise InvalidNativeResponse()
    if value.get("canAcceptDirectInput") is not None and type(value["canAcceptDirectInput"]) is not bool:
        raise InvalidNativeResponse()
    for key in ("parentThreadId", "attachedToThreadId", "forkedFromId"):
        if value.get(key) is not None and not valid_id(value[key]):
            raise InvalidNativeResponse()
    for key in ("model", "modelProvider", "reasoningEffort", "cwd", "name", "preview"):
        if value.get(key) is not None and not isinstance(value[key], str):
            raise InvalidNativeResponse()
    for key in ("updatedAt", "recencyAt"):
        number = value.get(key)
        if number is not None and not (
            type(number) is int
            and -(2**63) <= number < 2**63
            or type(number) is float
            and math.isfinite(number)
        ):
            raise InvalidNativeResponse()
    git = value.get("gitInfo")
    if git is not None and (
        not isinstance(git, dict) or git.get("branch") is not None and not isinstance(git["branch"], str)
    ):
        raise InvalidNativeResponse()
    return value


def read_thread(response, ident):
    thread = thread_metadata(response.get("thread") if isinstance(response, dict) else None)
    if thread["id"] != ident:
        raise InvalidNativeResponse()
    return thread


def page_data(response, seen=None):
    if not isinstance(response, dict) or not isinstance(response.get("data"), list):
        raise InvalidNativeResponse()
    cursor = response.get("nextCursor")
    if cursor is not None:
        if not isinstance(cursor, str) or not cursor.strip() or len(cursor) > 4096:
            raise InvalidNativeResponse()
        if seen is not None:
            if cursor in seen or len(seen) >= 1024:
                raise InvalidNativeResponse()
            seen.add(cursor)
    return response["data"], cursor


def loaded_page(response, seen):
    rows, cursor = page_data(response, seen)
    if any(not valid_id(ident) for ident in rows):
        raise InvalidNativeResponse()
    return rows, cursor


def catalog_page(response, seen=None):
    rows, cursor = page_data(response, seen)
    for row in rows:
        thread_metadata(row)
    return rows, cursor


def spawn_parent(row, *, include_saved=False):
    """Accept only native thread-spawn lineage, never a fork or an attached thread."""
    source = row.get("source")
    agent = source.get("subAgent") if isinstance(source, dict) else None
    spawn = agent.get("thread_spawn") if isinstance(agent, dict) else None
    if not isinstance(spawn, dict) or row.get("ephemeral") or row.get("attachedToThreadId"):
        return None
    parent = spawn.get("parent_thread_id")
    depth = spawn.get("depth")
    if (
        valid_id(parent)
        and parent != row["id"]
        and row.get("parentThreadId") in (None, parent)
        and type(depth) is int
        and depth > 0
        and (include_saved or row["status"]["type"] in ("active", "idle"))
    ):
        return parent
    return None


def waiting_for_approval(row):
    status = row["status"]
    return status["type"] == "active" and "waitingOnApproval" in status.get("activeFlags", ())


@dataclass
class LoadedSnapshot:
    threads: dict[str, tuple[dict, int]] = field(default_factory=dict)
    spawn_parents: dict[str, str] = field(default_factory=dict)
    waiting_children: set[str] = field(default_factory=set)
    unreadable: set[str] = field(default_factory=set)
    unverified_loaded: set[str] = field(default_factory=set)
    materialized: set[str] = field(default_factory=set)
    malformed: bool = False


async def discover(manager, rpc, check):
    """Stage every page before changing state. Never subscribe from a failed read."""
    ids = {}
    seen = set()
    cursor = None
    while True:
        response = await rpc.call("thread/loaded/list", {"cursor": cursor, "limit": 100})
        check()
        loaded, cursor = loaded_page(response, seen)
        ids.update(dict.fromkeys(ident for ident in loaded if manager.allowed(ident)))
        if cursor is None:
            break

    verified = set()
    result = LoadedSnapshot()
    candidates = list(ids)
    for offset in range(0, len(candidates), 100):
        subset = candidates[offset : offset + 100]
        params = manager.saved_params()
        # Extend only the loaded-account scan. Children never enter history or
        # the set of independently accessible and automatically attached roots.
        params.update(includedThreadIds=subset, limit=100, sourceKinds=[*SAVED_SOURCES, SPAWN_SOURCE])
        seen = set()
        while True:
            response = await rpc.call("thread/list", params)
            check()
            rows, cursor = catalog_page(response, seen)
            for row in rows:
                if row["id"] not in subset:
                    raise InvalidNativeResponse()
                result.materialized.add(row["id"])
                if manager.eligible(row) and not row.get("ephemeral"):
                    verified.add(row["id"])
                elif parent := spawn_parent(row):
                    result.spawn_parents[row["id"]] = parent
                    if waiting_for_approval(row):
                        result.waiting_children.add(row["id"])
            if cursor is None:
                break
            params["cursor"] = cursor

    for ident in ids:
        if ident not in verified and (
            ident in result.materialized
            or ident not in manager.created_here
            or manager.plan_release_pending(ident)
        ):
            result.unverified_loaded.add(ident)
            continue
        try:
            data, barrier = await rpc.request("thread/read", {"threadId": ident, "includeTurns": False})
            check()
            meta = read_thread(data, ident)
        except (RpcError, InvalidNativeResponse) as exc:
            check()
            result.unreadable.add(ident)
            result.malformed |= isinstance(exc, InvalidNativeResponse)
            continue
        if meta["status"]["type"] == "notLoaded":
            continue
        if manager.eligible(meta) and not meta.get("ephemeral"):
            result.threads[ident] = (meta, barrier)
        else:
            result.unverified_loaded.add(ident)
    return result


def merge_snapshot(manager: SessionManager, snapshot: LoadedSnapshot, previous, starting_seq: int, releases):
    # Publish in one event-loop turn. A close after the initial list wins
    # over even a late read. Preserve unrelated local creates and replacements.
    changed = False
    manager.created_here.difference_update(snapshot.materialized)
    for ident, deadline in tuple(manager.plan_release_hints.items()):
        if (
            releases.get(ident) == deadline
            and ident not in snapshot.threads
            and ident not in snapshot.unreadable
            and ident not in snapshot.unverified_loaded
        ):
            manager.plan_release_hints.pop(ident)
            changed = True
    for ident, state in previous.items():
        if (
            ident not in snapshot.threads
            and ident not in snapshot.unreadable
            and manager.states.get(ident) is state
        ):
            # An older scan or an account catalog gap cannot prove unload.
            # Retain only the deadline, never the unverified thread data.
            if state.plan_release_until and (
                releases.get(ident) != state.plan_release_until or ident in snapshot.unverified_loaded
            ):
                manager.plan_release_hints[ident] = state.plan_release_until
            manager.states.pop(ident)
            manager.verified.discard(ident)
            manager.created_here.discard(ident)
            changed = True
    if snapshot.unreadable:
        manager._quarantine(snapshot.unreadable)
    detached = []
    for ident, (meta, barrier) in snapshot.threads.items():
        state = manager.states.get(ident)
        if manager.removed_at.get(ident, 0) > starting_seq or state is not previous.get(ident):
            continue
        if not manager.allowed(ident):
            continue
        if state is None:
            state = manager.states[ident] = ThreadState(
                ident, meta, plan_release_until=manager.plan_release_hints.pop(ident, 0.0)
            )
            changed = True
        elif state.metadata != meta and state.event_seq <= barrier:
            state.update_metadata(meta)
            changed = True
        if state.stale_until is not None:
            state.stale_until = None
            changed = True
        manager.verified.add(ident)
        if not state.attached:
            detached.append(state)
    if manager.child_approvals.reconcile(manager, snapshot, starting_seq):
        changed = True
    waiting_roots = {
        path[-1] for child in snapshot.waiting_children if (path := manager.child_approvals.paths.get(child))
    }
    candidates = []
    for state in detached:
        if state.plan_release_until:
            # A scan already underway at unsubscribe dispatch cannot reattach
            # the thread. Neither the clock alone nor a saved page can wake it.
            if releases.get(state.id) != state.plan_release_until:
                continue
            if (
                monotonic() < state.plan_release_until
                and state.idle_plan_release
                and state.id not in waiting_roots
            ):
                continue
            state.plan_release_until = 0.0
            state.attach_retry = 0
            changed = True
        candidates.append(state)
    if changed:
        manager.catalog_changed()

    return candidates


async def refresh(manager: SessionManager, verify, timeout, fresh_seconds) -> dict:
    rpc = manager.ensure_connected()
    replay_deadline = monotonic() + timeout - 1
    previous = dict(manager.states)
    releases = manager.plan_release_hints | {
        ident: state.plan_release_until for ident, state in previous.items() if state.plan_release_until
    }
    epoch = manager.epoch
    starting_seq = manager.last_seq

    def current():
        if manager.epoch != epoch or manager.rpc is not rpc or not manager.connected:
            raise Conflict("账户或连接已变化。")

    snapshot = await discover(manager, rpc, current)
    current()
    if verify:
        verify()

    candidates = merge_snapshot(manager, snapshot, previous, starting_seq, releases)

    # Only this scan's current-account, loaded and individually read roots
    # may be attached. Recheck after waiting for the RPC send lock as well.
    history_seconds = min(4.0, timeout / 4)
    for state in candidates:
        current()
        if manager.states.get(state.id) is not state or state.id not in manager.verified:
            continue

        try:
            started = monotonic()
            await manager.attach(state, before_send=verify, history_seconds=min(2.0, history_seconds))
            history_seconds -= monotonic() - started
        except (InvalidNativeResponse, Conflict):
            current()
            if manager.states.get(state.id) is state:
                snapshot.malformed = True
                manager._quarantine([state.id])
        if manager.states.get(state.id) is state and not state.attached:
            snapshot.unreadable.add(state.id)

    def check_replay():
        current()
        if verify:
            verify()

    if snapshot.waiting_children:
        await manager.child_approvals.replay(
            manager, snapshot.waiting_children, check_replay, replay_deadline
        )
    current()
    if verify:
        verify()
    if not manager.synchronized:
        manager.synchronized = True
        manager.changed()
    if manager._scan_expiry:
        manager._scan_expiry.cancel()
    manager._scan_expiry = asyncio.get_running_loop().call_later(fresh_seconds, manager._expire_snapshot)
    manager._schedule_hint_expiry()
    health = manager.scan_health
    if snapshot.unreadable:
        health.failed("invalid_response" if snapshot.malformed else "partial")
        manager.catalog_changed()
    else:
        was_stale = health.stale
        if health.failures:
            manager.observations["scanRecoveries"] += 1
        health.succeeded()
        if was_stale or candidates:
            manager.catalog_changed()
    return {
        "total": len(manager.verified),
        "added": len(manager.verified - set(previous)),
        "removed": len(set(previous) - set(manager.states)),
        "unreadable": len(snapshot.unreadable),
    }


async def scan(manager: SessionManager, *, verify=None, timeout) -> dict:
    """Serialize workbench and on-demand scans against the same connection."""
    async with manager.scan_lock:
        epoch = manager.epoch
        if verify:
            verify()
        try:
            async with asyncio.timeout(timeout):
                return await manager.refresh(verify)
        except (PermissionError, KeyError, Conflict):
            raise
        except Exception as exc:
            if manager.epoch == epoch:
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
                manager.scan_failed(code)
            if isinstance(exc, (TimeoutError, RpcError, ConnectionError)):
                raise
            raise InvalidNativeResponse() from None


async def resume_saved(
    manager: SessionManager, ident: str, *, before_send: Callable[[], None] | None = None
) -> dict:
    """Explicitly wake one saved thread, with no new turn or execution-policy overrides."""

    def guard():
        if not manager.allowed(ident):
            raise KeyError(ident)
        if manager.plan_release_pending(ident):
            raise Conflict("正在等待 Codex 卸载会话，请稍后核对。")

    guard()
    async with manager.scan_lock:
        rpc = manager.ensure_connected()
        existing = manager.states.get(ident)
        guard()
        if existing and existing.stale_until is not None:
            raise Conflict("会话待核验，请先重新扫描。")
        # Revalidate membership of this ID in the current account's non-archived saved threads.
        epoch = manager.epoch
        result = await rpc.call("thread/list", manager.saved_params(ident=ident))
        if epoch != manager.epoch or manager.states.get(ident) is not existing:
            raise Conflict("账户或连接已变化。")
        guard()
        meta = next(
            (
                t
                for t in catalog_page(result)[0]
                if t.get("id") == ident and manager.eligible(t) and not t.get("ephemeral")
            ),
            None,
        )
        if meta is None:
            raise KeyError(ident)
        if existing and existing.attached and existing.metadata.get("status", {}).get("type") != "notLoaded":
            return {"thread": existing.summary()}
        manager.verified.add(ident)
        s = existing or ThreadState(ident, meta)
        manager.states[ident] = s
        s.attach_retry = 0
        try:
            await manager.attach(s, strict=True, before_send=before_send)
            if (
                not s.attached
                or manager.states.get(ident) is not s
                or s.metadata.get("status", {}).get("type") == "notLoaded"
            ):
                raise Conflict("会话尚未成功加载，请刷新状态后重试。")
            manager.changed()
            return {"thread": s.summary()}
        except BaseException:
            # Do not leave a phantom live thread or automatically retry a user-initiated restore.
            if not existing and manager.states.get(ident) is s and not s.attached:
                manager.states.pop(ident, None)
                manager.verified.discard(ident)
                manager.changed()
            raise
