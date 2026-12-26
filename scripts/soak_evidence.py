"""Evidence for the isolated Codex RC exercise. Never serialize identities or payloads."""

from __future__ import annotations

import math
import re
import time
from uuid import UUID

SCHEMA = 2
PULSE_SECONDS = 10
READS = ("catalog", "transcript")
READ_COUNTERS = ("attempts", "valid", "empty", "plannedFaults", "errors")
EVENT_COUNTERS = (
    "frames",
    "initialFrames",
    "offlineTargets",
    "expected",
    "matched",
    "coalesced",
    "duplicates",
    "timeouts",
    "unexpected",
)


class DeliveryLedger:
    """Account for a notification per authorized device, target, epoch and revision."""

    def __init__(self, scopes, samples):
        self.scopes = [frozenset(targets) for targets in scopes]
        self.snapshots = [None] * len(scopes)
        self.clients = [
            {
                **{read: dict.fromkeys(READ_COUNTERS, 0) for read in READS},
                **dict.fromkeys(EVENT_COUNTERS, 0),
            }
            for _ in scopes
        ]
        self.samples = samples
        self.injected = 0
        self.pending = {}

    def disconnect(self, client):
        self.snapshots[client] = None

    def ready(self, epochs):
        return all(
            snapshot is not None
            and scope == snapshot.keys()
            and all(epochs.get(target) == snapshot[target]["epoch"] for target in scope)
            for snapshot, scope in zip(self.snapshots, self.scopes, strict=True)
        )

    def expect(self, target, epoch, revision, when, *, burst=False):
        recipients = [i for i, scope in enumerate(self.scopes) if target in scope]
        if not recipients:
            raise ValueError("No authorized device for injection")
        for client in recipients:
            snapshot = self.snapshots[client]
            if not snapshot or target not in snapshot or snapshot[target]["epoch"] != epoch:
                raise ValueError("Recipient not ready for this connection epoch")
            if snapshot[target]["revision"] >= revision or (client, target, epoch, revision) in self.pending:
                raise ValueError("Control revision is not new")
        self.injected += 1
        for client in recipients:
            self.pending[client, target, epoch, revision] = (when, burst)
            self.clients[client]["expected"] += 1

    def observe(self, client, targets, when):
        stats = self.clients[client]
        stats["frames"] += 1
        previous = self.snapshots[client]
        if not targets.keys() <= self.scopes[client]:
            stats["unexpected"] += 1
            raise ValueError("Cross-owner event frame")
        if previous is None:
            stats["initialFrames"] += 1
        elif previous == targets:
            stats["duplicates"] += 1
            return
        else:
            stats["offlineTargets"] += len(previous.keys() - targets.keys())
        self.snapshots[client] = targets
        for key, (start, burst) in tuple(self.pending.items()):
            owner, target, epoch, revision = key
            if owner != client or target not in targets or targets[target]["epoch"] != epoch:
                continue
            received = targets[target]["revision"]
            if received == revision:
                self.samples.append((when - start) * 1000)
                stats["matched"] += 1
            elif burst and received > revision:
                stats["coalesced"] += 1
            else:
                continue
            del self.pending[key]

    def timeout(self):
        for client, *_ in self.pending:
            self.clients[client]["timeouts"] += 1
        self.pending.clear()

    def summary(self):
        return {
            "injected": self.injected,
            "pending": len(self.pending),
            **{name: sum(client[name] for client in self.clients) for name in EVENT_COUNTERS},
        }


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _count(value):
    return type(value) is int and value >= 0


def check_coverage(report):
    """Reject missing or contradictory evidence, including a healthy HTTP-only run."""
    totals = report["counts"]
    delivery = report["delivery"]
    clients = report["clients"]
    observations = report["observations"]
    duration = report["durationSeconds"]
    _require(len(clients) == report["browserClients"] == 2 * report["users"], "Missing device evidence")
    _require(report["targets"] == len(clients) and len(clients) > 0, "Wrong device or target count")
    _require(
        observations["http429"] == 0 and observations["unknownOperations"] == 0,
        "Throttle or unresolved operation",
    )
    _require(all(_count(value) for value in totals.values()), "Invalid counters")
    _require(all(_count(value) for value in delivery.values()), "Invalid event evidence")
    for name in EVENT_COUNTERS:
        _require(delivery[name] == sum(c[name] for c in clients), "Inconsistent device counters")
    _require(
        delivery["pending"] == delivery["timeouts"] == delivery["unexpected"] == 0
        and delivery["expected"] == 2 * delivery["injected"] > 0
        and delivery["matched"] + delivery["coalesced"] == delivery["expected"]
        and delivery["matched"] == totals["events"],
        "Incomplete event delivery",
    )
    # Lower bounds allow slow machines and planned interruptions, not one-sample runs.
    min_pulses = max(1, int(duration / (PULSE_SECONDS * 3)))
    min_reads = max(1, int(duration / (3 * (report["intervalSeconds"] + report["slowTargetMs"] / 1000 + 1))))
    for client in clients:
        _require(all(_count(client[key]) for key in EVENT_COUNTERS), "Invalid device counters")
        _require(
            client["matched"] >= 2 * min_pulses
            and client["expected"] == client["matched"] + client["coalesced"]
            and client["matched"] <= 2 * (client["frames"] - client["duplicates"] - client["initialFrames"])
            and client["initialFrames"] >= 1 + totals["runtimeRestarts"],
            "Incomplete device delivery",
        )
        for name in READS:
            read = client[name]
            _require(all(_count(read[key]) for key in READ_COUNTERS), "Invalid read counters")
            _require(
                read["attempts"] == read["valid"] + read["plannedFaults"] + read["errors"]
                and read["empty"] <= read["plannedFaults"]
                and not read["errors"]
                and read["valid"] >= min_reads,
                "Missing valid device reads",
            )
    for name in READS:
        _require(totals[name] == sum(c[name]["valid"] for c in clients), "Inconsistent read count")
    for name in (*READS, "events", "eventLoopLag", "sqliteWriterReservation"):
        metric = observations["latency"][name]
        _require(
            metric["unit"] == "ms"
            and _count(metric["sampleCount"])
            and _count(metric["totalObserved"])
            and metric["totalObserved"] > 0
            and metric["sampleCount"] == min(metric["totalObserved"], metric["windowSize"])
            and metric["windowSize"] == (10000 if name in totals else 4096)
            and all(_number(metric[key]) for key in ("p50", "p95", "p99"))
            and metric["p50"] <= metric["p95"] <= metric["p99"],
            "Invalid latency evidence",
        )
        if name in totals:
            _require(
                metric["totalObserved"] == totals[name] and report["p95Ms"][name] == metric["p95"],
                "Sample count or percentile mismatch",
            )
    if report["users"] > 1:
        _require(totals["isolation"] >= len(clients), "Missing cross-owner check")
    faults = totals["faults"] + totals["runtimeRestarts"]
    _require(
        totals["revocations"] == faults
        and delivery["offlineTargets"] >= 2 * totals["faults"]
        and totals["staleWrites"] == totals["faults"] + report["targets"] * totals["runtimeRestarts"]
        and faults >= max(0, int(duration / report["faultIntervalSeconds"]) - 1)
        and totals["runtimeRestarts"] == max(0, faults - 1) // report["restartEvery"],
        "Missing planned failure or recovery check",
    )


def require_build(build):
    _require(
        re.fullmatch("[0-9a-f]{40}", build["commit"] or "")
        and re.fullmatch("[0-9a-f]{64}", build["sourceAndBundleSha256"])
        and build["bundlePresent"] is True
        and build["clean"] is True,
        "Formal runs require a clean checkout and a built frontend",
    )


def baseline_ready(result, *, build, settings, now=None):
    """Only a recent complete baseline of this exact build and load admits a 72h candidate."""
    now = time.time() if now is None else now
    try:
        _require(
            result["schemaVersion"] == SCHEMA
            and result["observer"] == "ASGI"
            and result["errors"] == []
            and result["baselineRunId"] is None,
            "Invalid or failed baseline",
        )
        _require(str(UUID(result["runId"])) == result["runId"], "Missing baseline run identity")
        duration = result["durationSeconds"]
        _require(
            _count(duration)
            and 86400 <= duration < 259200
            and result["users"] == 5
            and result["targets"] == 10
            and result["browserClients"] == 10
            and result["metadata"] >= 1000
            and all(result[key] == value for key, value in settings.items()),
            "Capacity, duration or load mismatch",
        )
        require_build(build)
        _require(result["observations"]["build"] == build, "Baseline belongs to a different build or host")
        _require(result["complete"] is True, "Baseline was interrupted or is incomplete")
        elapsed = result["elapsedSeconds"]
        _require(
            _number(elapsed)
            and duration <= elapsed < duration + 180
            and _number(result["startedAt"])
            and _number(result["finishedAt"])
            and 0 <= now - result["finishedAt"] <= 86400
            and abs(result["finishedAt"] - result["startedAt"] - elapsed) < 60,
            "Stale or inconsistent baseline timing",
        )
        check_coverage(result)
        _require(
            result["counts"]["runtimeRestarts"] > 0 and result["counts"]["faults"] > 0,
            "Both disconnect and application restart required",
        )
        return True
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, ZeroDivisionError) as exc:
        raise ValueError("Incomplete baseline evidence") from exc
