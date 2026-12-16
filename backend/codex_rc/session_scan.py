"""Read and validate a complete, current-account loaded-thread projection."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from time import monotonic, time

from .domain import SAVED_SOURCES
from .rpc import RpcError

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


def spawn_parent(row):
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
        and row["status"]["type"] in ("active", "idle")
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
        if ident not in verified and (ident in result.materialized or ident not in manager.created_here):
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
        if manager.eligible(meta) and not meta.get("ephemeral") and meta["status"]["type"] != "notLoaded":
            result.threads[ident] = (meta, barrier)
    return result
