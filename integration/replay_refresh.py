"""Bind 018/019 navigation counters only to their own batches. Keep earlier readers byte-identical."""

import re

from candidate_controls import bound
from batch import require
import explain
import paired
import rollup

BATCHES = {"6a8307a74bd44900a0c20c5c0cc4cd73", "ff23fea8d6d2488abcb3e72a2455af0f"}
BLANK_REFRESH = {
    "confirmedSend",
    "reloadStarted",
    "reloadHistoryRequests",
    "reloadHistoryReceived",
    "reloadFailedScript",
    "reloadFailedStylesheet",
    "reloadFailedHistory",
    "reloadFailedOther",
    "priorPendingRequests",
    "freshPendingRequests",
}
ID = re.compile(r"(?:[A-Za-z0-9_.:-]{1,120}|W20-057/066)")
ERROR_KEYS = {
    f"{phase}_{resource}_errors"
    for phase in ("cancel", "reload", "other")
    for resource in (
        "session",
        "pending",
        "targets",
        "operations",
        "limits",
        "control",
        "transcript",
        "unknown",
    )
}
COUNT_FIELDS = rollup.BLANK_FIELDS | BLANK_REFRESH


def blank_events(counts, *, passed=True):
    require(
        isinstance(counts, dict) and counts.keys() <= COUNT_FIELDS | ERROR_KEYS,
        "Unexpected blank page diagnostics",
    )
    required = COUNT_FIELDS if passed else COUNT_FIELDS - {"priorPendingRequests", "freshPendingRequests"}
    require(
        required <= counts.keys() and all(type(v) is int and v >= 0 for v in counts.values()),
        "Invalid blank counters",
    )
    return dict(sorted(counts.items()))


def counters(report):
    allowed = (
        BLANK_REFRESH
        | ERROR_KEYS
        | {
            "installed",
            "disconnected",
            "connections",
            "limitsInterrupted",
            "limitsHeaders",
            "limitsFinished",
            "quotaReads",
            "quotaAt1",
            "quotaAt2",
            "quotaInterval",
        }
    )
    timing = report.get("timing", {})
    require(
        timing.keys() <= {"held", "cancelled", "delayMs", "reloads", "entryReads", "truncated"},
        "Unknown timing field",
    )
    events = report.get("events", {})
    public = {k: events[k] for k in sorted(allowed & events.keys())}
    require(
        all(type(v) is int and v >= 0 for v in [*public.values(), *timing.values()]),
        "Invalid refresh counter",
    )
    return dict(timing=timing, events=public)


def blank_result(scenario, report, extra=frozenset()):
    events = report.get("events", {})
    if not BLANK_REFRESH <= events.keys() or not all(type(n) is int and n >= 0 for n in events.values()):
        return False
    return (
        not any(events.get(key, 0) for key in ERROR_KEYS | {"pageOther", "pagePendingAccess"})
        and events["confirmedSend"] == events["reloadStarted"] == events["reloadHistoryReceived"] == 1
        and events["reloadHistoryRequests"] >= 1
        and events["priorPendingRequests"] >= 1
        and events["freshPendingRequests"] >= 1
        and bound(explain.blank_result, BLANK_PAGE=explain.BLANK_PAGE | {"INT-035.pending"} | extra)(
            scenario, report
        )
    )


def identifier(batch, case):
    return ID if batch in BATCHES and case == "nav-disconnect" else paired.ID


def summarize(batch, report, code, engine, group, case, count, view=None):
    check = blank_result if batch in BATCHES else explain.blank_result
    return bound(paired.summarize, blank_result=check, ID=identifier(batch, case))(
        report, code, engine, group, case, count, view
    )


def verify(row, raw, expected, batch, proof):
    if batch not in BATCHES:
        return rollup.verify(row, raw, expected, batch, proof)

    def summary(*args):
        return summarize(batch, *args)

    def diagnostics(counts):
        return blank_events(counts, passed=row["passed"])

    return bound(rollup.verify, summarize=summary, blank_events=diagnostics)(row, raw, expected, batch, proof)
