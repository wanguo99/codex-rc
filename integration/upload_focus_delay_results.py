"""Read 015 synthetic late-offer receipts without treating successful observation as a pass."""

from types import SimpleNamespace

from batch import require
from candidate_controls import bound
import upload_focus_delay as run
import upload_destination_extra_results as prior
import upload_destination_results as direct

STEPS = {
    "INT.destination.original": 180,
    "INT.focus.picker": 213,
    "INT.focus.before": 232,
    "INT.destination.receipt": 284,
    "INT.destination.finish": 301,
    "FE3.account.scope": 75,
}
SIZE = 1048577
FLAGS = (*direct.FLAGS, "cancelFocused", "confirmFocused", "originalShown")


def verdict(group, case, page, host):
    require(group in ("B", "D") and case in run.CASES, "Unsupported delayed case")
    direct.native(host, group, case)
    same = case.endswith("Same")
    transit = case.startswith("transit")
    require(
        host["verified"]
        and host["steps"] == 3 - int(same)
        and host["previousReads"] == 1 + int(same)
        and host["currentReads"] == 2 * int(not same)
        and (not same or host["pendingReads"] == 0)
        and not any(host[k] for k in ("errors", "threadStarts", "starts", "steers", "interrupts", "answers")),
        "Missing or different same-session evidence",
    )
    require(
        set(page) == {*FLAGS, *direct.COUNTS, "case", "group", "statuses", "transport", "forwarded"}
        and page["group"] == group
        and page["case"] == case
        and all(type(page[k]) is bool for k in FLAGS)
        and direct.integers(page, (*direct.COUNTS, "forwarded"))
        and page["forwarded"] == int(transit)
        and page["originalShown"]
        and page["cancelFocused"]
        and page["confirmFocused"]
        and not any(page[k] for k in ("visibleBefore", "catalogBefore", "controlsBefore"))
        and isinstance(page["statuses"], list)
        and all(type(v) is int and 100 <= v < 600 for v in page["statuses"]),
        "Incomplete offer, focus, timing or status evidence",
    )
    flow = page["transport"]
    n = page["attempts"]
    seq = flow["sequence"]
    require(
        set(flow) == {*direct.TRANSPORT, "sameScope", "sequence", "sentSizes"}
        and direct.integers(flow, direct.TRANSPORT)
        and flow["sameScope"] is True
        and not flow["movedControl"]
        and not flow["movedCatalog"]
        and flow["held"] == flow["released"] == int(not transit)
        and isinstance(seq, list)
        and seq[:1] == ["old"]
        and set(seq) <= {"old", "post"}
        and len(page["statuses"]) == seq.count("post") == n <= 1
        and (not n or seq[-1] == "post")
        and (not transit or n == 1)
        and flow["sentSizes"] == [SIZE] * n
        and all(type(v) is int for v in flow["sentSizes"])
        and page["exactReceipts"] == page["statuses"].count(201),
        "Different GET and POST order or loss of delivery proof",
    )
    if (
        host["original"] != host["originalExact"]
        or host["changed"] != host["changedExact"]
        or host["original"] + host["changed"] != page["exactReceipts"]
    ):
        return "storage-mismatch"
    if host["changed"]:
        return "changed-directory"
    if not page["draft"]:
        return "draft-lost"
    if same and page["statuses"] == [201] and page["successNotice"] and not page["changedNotice"]:
        return "confirmed-original"
    if not same and not page["successNotice"] and page["changedNotice"] and not host["original"]:
        return "reselect"
    return "unconfirmed"


def parse(lane, label, code, text, served):
    require(lane == run.LANE and label in run.profiles(lane), "Wrong delayed profile")
    # Reuse the 010 supplement's exact backend, browser, line, count and failure checks.
    scoped = SimpleNamespace(CASES=run.CASES, DIRECT=(), SCRIPT=run.PAIR)
    return bound(prior.observation, lab=scoped, STEPS=STEPS, verdict=verdict)(label, code, text, served)


def validate(label, row):
    require(label in run.profiles(run.LANE), "Different group or case")
    group, _, _, case = label.split("-")
    require(row["checks"] == list(STEPS)[: len(row["checks"])], "Missing or reordered check")
    if row["exit"]:
        require(
            row["result"] == "unobserved"
            and row["reason"] in ("fixture-or-report", "timeout", "exception", "assertion"),
            "Unobserved attempt cannot count as a business result",
        )
        if "host" in row:
            direct.native(row["host"], group, case)
        if "partial" in row:
            direct.verify_partial(row["partial"])
        return
    require(
        row["browser"] == direct.ENGINES["chromium"]
        and row["checks"] == list(STEPS)
        and row["result"] == verdict(group, case, row["page"], row["host"]),
        "Wrong delayed verdict",
    )
