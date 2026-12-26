"""Process-local, owner/target scoped read admission and failure diagnostics."""

import asyncio
import logging
from time import monotonic

from fastapi import HTTPException

from ..domain import StaleScope

log = logging.getLogger(__name__)


class ReadLimitExceeded(HTTPException):
    def __init__(self, limit: str):
        super().__init__(429, "环境读取请求过多，请稍候。", headers={"Retry-After": "1"})
        self.limit = limit


class ReadBudget:
    wait_seconds = 1.5
    target_limit = 4
    owner_limit = 12
    total_limit = 32

    def __init__(self):
        self.waiting: dict[asyncio.Future, tuple[str, str]] = {}
        self.targets: dict[str, int] = {}
        self.owners: dict[str, int] = {}

    def acquire(self, owner: str, target: str):
        if self.targets.get(target, 0) >= self.target_limit:
            raise ReadLimitExceeded("target")
        if self.owners.get(owner, 0) >= self.owner_limit:
            raise ReadLimitExceeded("owner")
        if sum(self.targets.values()) >= self.total_limit:
            raise ReadLimitExceeded("process")
        self.targets[target] = self.targets.get(target, 0) + 1
        self.owners[owner] = self.owners.get(owner, 0) + 1

    async def acquire_read(self, connections, owner, target):
        """Absorb short multi-device bursts without crossing a connection epoch."""
        user = owner.user_id
        try:
            self.acquire(user, target)
            return
        except ReadLimitExceeded as exc:
            if (
                exc.limit != "target"
                or len(self.waiting) >= self.total_limit
                or sum(uid == user for uid, _ in self.waiting.values()) >= self.owner_limit
                or sum(key == target for _, key in self.waiting.values()) >= self.target_limit
            ):
                raise
        entry = connections.reader(owner, target)
        epoch = entry.manager.epoch
        waiter = asyncio.get_running_loop().create_future()
        self.waiting[waiter] = user, target
        try:
            async with asyncio.timeout(self.wait_seconds):
                await waiter
            if connections.reader(owner, target) is not entry or entry.manager.epoch != epoch:
                raise StaleScope("运行环境连接已变化。")
        except BaseException as exc:
            # A release may already have reserved this slot before cancellation.
            if self.waiting.pop(waiter, None) is None:
                self.release(user, target)
            if isinstance(exc, TimeoutError):
                raise ReadLimitExceeded("target") from None
            raise

    def release(self, owner: str, target: str):
        for counts, key in ((self.targets, target), (self.owners, owner)):
            counts[key] -= 1
            if not counts[key]:
                del counts[key]
        for waiter, (user, queued) in tuple(self.waiting.items()):
            if waiter.done():
                continue
            try:
                self.acquire(user, queued)
            except ReadLimitExceeded:
                continue
            del self.waiting[waiter]
            waiter.set_result(None)
            break


class ReadFailureLog:
    """Bound log volume and cardinality without retaining any request data."""

    def __init__(self):
        self.samples = {}

    def record(self, request, status, request_id, limit=None, reason=None):
        if request.method != "GET" or status not in (409, 429, 503):
            return
        view = getattr(request.scope.get("endpoint"), "__name__", "")
        if (
            view == "read"
            and getattr(request.scope.get("route"), "path", "") == "/api/v2/targets/{target_id}/preferences"
        ):
            view = "preferences"
        if view not in (
            "preferences",
            "pending_index",
            "active_threads",
            "threads",
            "transcript",
            "child_transcript",
            "item",
            "get_reading",
            "delete_diagnostics",
            "message_time",
            "control",
            "limits",
            "interactions",
        ):
            return
        if status == 429 and limit is None:
            limit = "request_rate"
        key = view, status, limit, reason
        now = monotonic()
        # The selected transcript can automatically retry its first 503 once.
        # Capture both request IDs while still bounding repeated failures.
        samples = 2 if view == "transcript" and status == 503 else 1
        previous, count = self.samples.get(key, (None, 0))
        if previous is not None and now - previous < 30:
            self.samples[key] = previous, count + 1
            if count >= samples:
                return
            skipped = 0
        else:
            self.samples[key] = now, 1
            skipped = max(0, count - samples)
        log.warning(
            "Workspace read failed view=%s status=%d limit=%s request_id=%s suppressed=%d reason=%s",
            view,
            status,
            limit or "-",
            request_id,
            skipped,
            reason or "-",
        )
