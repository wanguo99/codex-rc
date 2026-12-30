"""Verify A delivery before dispatch or after acceptance when a different target is selected."""

import json

from a_browser import main
from batch import require
import paired

CASES = tuple(
    f"{action}-{phase}" for action in ("start", "steer", "interrupt") for phase in ("before", "after")
)
CHECKS = [
    "INT.switch.setup",
    "INT.switch.held",
    "INT.switch.peer",
    "INT.switch.released",
    "INT.switch.return",
    "INT.switch.draft",
    "FE3.account.scope",
]


def receipts(data, code, engine, count, case):
    require(case in CASES, "Invalid delivery scenario")
    lines = data.splitlines()
    reports = [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]
    facts = [json.loads(line[7:]) for line in lines if line.startswith("NATIVE ")]
    raw = reports[0] if len(reports) == 1 else {}
    result = paired.summarize(raw, code, engine, "A", "delivery-switch", count)
    require(result["checks"] == CHECKS[: len(result["checks"])], "Unknown switch check")
    if result["passed"]:
        action, phase = case.split("-")
        calls = [] if action == "start" else ["turn/start"]
        if phase == "after":
            calls.append("turn/" + action)
        expected = dict(first=calls, second=[], checks=4)
        require(result["checks"] == CHECKS and facts == [expected], "Unexpected native actions")
        result["native"] = expected
    else:
        if raw.get("kind") in ("assertion", "timeout", "exception"):
            result["kind"] = raw["kind"]
        if result["failure"] not in CHECKS:
            result["failure"] = "unverified"
        if type(raw.get("line")) is int and 0 < raw["line"] < 500:
            result["line"] = raw["line"]
    return result


if __name__ == "__main__":
    raise SystemExit(main("delivery_switch", __doc__, receipts, cases=CASES))
