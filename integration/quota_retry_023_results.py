"""Read the first 023 quota probe, binding every per-case timestamp to its TAP outcome."""

from argparse import ArgumentParser
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
from priority_018_web import outcome
import quota_retry_023 as driver
from scripts.build.common import digest

NAMES = [
    "persistent-headers",
    "persistent-body",
    "retry-success",
    "disconnect-backoff",
    "cancel-backoff",
    "401",
    "403",
    *(f"{reason}-{late}" for reason in ("revoke", "account", "disconnect") for late in ("success", "error")),
]
TITLES = ["INT-060 " + name for name in NAMES]
LIMIT_ERROR = "H064 transport retry limit exceeded"


def checked(row, name, failed):
    require(
        set(row) == {"name", "business", "h064", "h070", "samples", "abort", "unexpected"}
        and row["name"] == name,
        "Wrong observation",
    )
    exact(row["unexpected"], 0, "Unexpected request")
    account = name.startswith("account-")
    revoked = name.startswith("revoke-")
    cancel = name == "cancel-backoff"
    denied = name in ("401", "403")
    late = account or revoked or name in ("disconnect-success", "disconnect-error")
    exact(row["abort"], True if late else None, "Wrong cancellation")
    reads = [-30000, 0, 30000] if denied else [0, 525] if account else [0] if revoked else [0, 30000]
    exact(row["business"], reads, "Wrong business clock")
    calls = row["h064"]
    require(
        isinstance(calls, list) and all(type(t) is int for t in calls) and calls == sorted(calls),
        "Invalid H064 times",
    )
    if name.startswith("persistent-"):
        require(
            calls and calls[0] == 0 and calls[-1] == 30000 and all(0 < t < 12000 for t in calls[1:-1]),
            "Invalid retry window",
        )
        require(failed == (len(calls) - 1 > 2), "Retry verdict inconsistent with H064 dispatch count")
        pending = [30000]
    else:
        require(not failed, "Review additional failure")
        expected = [-30000, 0] if denied else [0, 350] if late or name == "retry-success" else [0]
        if not revoked and not cancel:
            expected.append(525 if account else 30000)
        exact(calls, expected, "Mixed retry control")
        pending = []
        if denied:
            pending.append(-30000)
        if name == "retry-success":
            pending.append(350)
        if not revoked and not cancel:
            pending.append(525 if account else 30000)
    exact(row["h070"], pending, "Wrong H070 verification")
    states = []

    def point(at, stamp):
        states.append([at, sum(t <= at for t in reads), sum(t <= at for t in calls), stamp, False])

    if denied:
        point(-30000, 1)
    if late:
        point(525, 2 if account else None)
    point(29999, 2 if account or name == "retry-success" else None)
    if not account and not revoked:
        point(30000, None if cancel else 2)
    exact(row["samples"], states, "Counters or cached value changed")
    return dict(row, state="failed" if failed else "passed")


def observations(text, code):
    require(type(code) is int and code in (0, 1), "Invalid Node exit")
    require(text.splitlines().count(f"1..{len(NAMES)}") == 1, "Wrong plan")
    counts = bound(outcome, SUITES={"quota": TITLES})("quota", text, code)
    sections = text.split("# Subtest: ")[1:]
    require(len(sections) == len(NAMES) and text.count("# QUOTA ") == len(NAMES), "Incomplete sources")
    rows = []
    for i, (name, section) in enumerate(zip(NAMES, sections, strict=True), 1):
        failed = i in counts.get("failedTests", [])
        line = ("not ok " if failed else "ok ") + str(i) + " - " + TITLES[i - 1]
        require(section.splitlines()[:2] == [TITLES[i - 1], line], "Different case")
        if failed:
            require(
                f"  error: '{LIMIT_ERROR}'" in section.splitlines()
                and "  code: 'ERR_ASSERTION'" in section.splitlines(),
                "Unexpected failure",
            )
        [data] = re.findall("^# QUOTA (.+)$", section, re.M)
        rows.append(checked(json.loads(data, object_pairs_hook=unique), name, failed))
    return counts, rows


def report(matrix, folder):
    _, _, info = driver.source(matrix, folder)
    plan = read(folder / "plan.json")
    require(
        re.fullmatch("[a-f0-9]{32}", plan["attempt"]) and re.fullmatch(r"v\d+\.\d+\.\d+", plan["node"]),
        "Invalid attempt ID or runtime",
    )
    exact(plan, dict(info, attempt=plan["attempt"], node=plan["node"]), "Changed input")
    record = read(folder / "run.json")
    log = folder / "source.log"
    require(log.is_file() and not log.is_symlink(), "Missing TAP")
    exact(record, dict(plan, exit=record["exit"], log=digest(log)), "Different run log")
    counts, rows = observations(log.read_text(), record["exit"])
    return dict(record, totals=counts, cases=rows)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--private", action="store_true")
    args = cli.parse_args()
    result = report(args.matrix.resolve(strict=True), args.folder.absolute())
    dest = args.folder if args.private else driver.receipt.DOC
    driver.receipt.output(dest / "quota-retry.json", result, args.export or args.private)
    print(result["totals"])
    raise SystemExit(result["exit"])
