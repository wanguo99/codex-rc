"""Replay six mainline P1 reports against the original Web in a verified 018 matrix."""

from functools import cache
import json
import sys

from batch import ROOT, require
from message_states import unique
import paired
import replay
from scripts.build.common import digest

PINS = ROOT / "integration/batches/018.json"
PINS_SHA = "9991ede4fcd2a1ff8175fb5d91ca54662adff7d3f4a083712e45896936c7ab85"
PRIOR = ROOT / "docs/acceptance/017/priority.jsonl"
PRIOR_SHA = "9f053cb584afa0de73df3c84fd952b306c6d6ea59bfb1aca5fdd6793e6a80daf"
ISSUES = {
    "coalesced": "INT-002",
    "pending-dismissal": "INT-047",
    "detached": "INT-004",
    "receipts": "INT-005",
    "capability-receipts-distinct": "INT-005",
    "task-views-start": "INT-034",
    "task-views-steer": "INT-034",
    "report": "INT-001",
    "timeout": "INT-001",
}
DISTINCT = "capability-receipts-distinct"


@cache
def expected():
    """Require the entire reviewed check sequence. Never use the prior verdict for a new input."""
    require(digest(PRIOR) == PRIOR_SHA, "Review changed control ledger")
    checks = {}
    for line in PRIOR.read_bytes().splitlines():
        row = json.loads(line, object_pairs_hook=unique)
        case = row["case"]
        if case not in {"clients", *ISSUES} or not row["passed"]:
            continue
        value = tuple(row["checks"])
        require(value and value == checks.setdefault(case, value), "Ambiguous prior assertions")
    # Both operation-number variants use the same five checks and native verifier.
    checks[DISTINCT] = checks["receipts"]
    require(checks.keys() == {"clients", *ISSUES}, "Incomplete controls")
    return checks


def assess(row, report):
    view = "touch" if row["view"] == "touch" else "mouse"
    return bool(
        row["passed"]
        and tuple(row["checks"]) == expected()[row["case"]]
        and any(check.get("input") == view for check in report["checks"])
    )


def run(args):
    require(digest(args.pins) == digest(PINS) == PINS_SHA, "Expected fixed 018 pins")
    require(
        set(args.groups) <= {"A", "C"} and set(args.cases) <= ISSUES.keys(), "Use the original Web controls"
    )
    expected()
    return replay.run(args, assess=assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", nargs="+", choices=("A", "C"), required=True)
    parser.add_argument("--cases", nargs="+", choices=tuple(ISSUES), default=list(ISSUES))
    parser.add_argument("--engines", nargs="+", choices=paired.ENGINES, default=list(paired.ENGINES))
    parser.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop", "touch"])
    sys.exit(run(parser.parse_args()))
