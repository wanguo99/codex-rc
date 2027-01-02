"""A only. Check a synthetic unknown answer, dual-client reconnect, manual review and explicit retry."""

import json

from a_browser import main
from batch import require
import paired

CHECKS = [
    "INT.answer." + step
    for step in (
        "scope",
        "question",
        "unknown",
        "repeat",
        "conflict",
        "reconnect",
        "history",
        "cancel",
        "review",
        "released",
        "retry",
        "finish",
    )
] + ["FE3.account.scope"] * 2
NATIVE = [
    {"step": step, "steers": 2 if step in ("retry", "finish", "verified") else 1}
    for step in (
        "unknown",
        "repeat",
        "conflict",
        "reconnect",
        "cancel",
        "review",
        "released",
        "retry",
        "finish",
        "verified",
    )
]


def receipts(data, code, engine, count, case=None):
    """Only return verified checkpoints, numeric counts, and fixed failure labels."""
    require(case is None, "Unexpected answer case")
    lines = data.splitlines()
    reports = [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]
    facts = [json.loads(line.removeprefix("ANSWER ")) for line in lines if line.startswith("ANSWER ")]
    require(len(reports) <= 1, "Repeated browser report")
    report = reports[0] if reports else {}
    result = paired.summarize(report, code, engine, "A", "answer-uncertain", count)
    ids = result["checks"]
    require(ids == CHECKS[: len(ids)], "Unexpected answer check")
    require(
        facts == NATIVE[: len(facts)] and all(type(row["steers"]) is int for row in facts),
        "Unverified native count",
    )
    result["native"] = facts
    if result["passed"]:
        require(
            ids == CHECKS and facts == NATIVE and not report.get("boundary"), "Incomplete answer evidence"
        )
    else:
        if result["failure"] not in CHECKS:
            result["failure"] = "unverified"
        if type(report.get("line")) is int and 0 < report["line"] <= 1000:
            result["line"] = report["line"]
        if report.get("kind") in ("assertion", "timeout", "exception"):
            result["kind"] = report["kind"]
        result["next"] = CHECKS[len(ids)] if len(ids) < len(CHECKS) else "native-verification"
    return result


if __name__ == "__main__":
    raise SystemExit(main("answer_uncertain", __doc__, receipts))
