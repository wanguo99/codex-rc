"""Process-local, owner/target scoped read admission and failure diagnostics."""

import logging
from time import monotonic

from fastapi import HTTPException

log = logging.getLogger(__name__)


class ReadLimitExceeded(HTTPException):
    def __init__(self, limit: str):
        super().__init__(429, "环境读取请求过多，请稍候。", headers={"Retry-After": "1"})
        self.limit = limit


class ReadBudget:
    target_limit = 4
    owner_limit = 12
    total_limit = 32

    def __init__(self):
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

    def release(self, owner: str, target: str):
        for counts, key in ((self.targets, target), (self.owners, owner)):
            counts[key] -= 1
            if not counts[key]:
                del counts[key]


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
