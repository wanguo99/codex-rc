"""Cross-check 022's first failures, retries and isolation controls without exposing private logs."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from batch import ROOT, read_pins, require
from decision_022 import ID, LOCK
import replay
import replay_evidence
import replay_trace
from scripts.build.common import digest

ARCHIVE = ROOT / "docs/acceptance/022"
BOTH = "clients selection"
ALL = "clients revision selection batch order"
FIRST = {
    "web-ab": ("AB", ALL, "desktop touch"),
    "web-c": ("C", ALL, "desktop touch"),
    "web-d": ("D", ALL, "desktop touch"),
    "serial-bd": ("BD", BOTH, "touch"),
}
CONTROL = {name: ("BD", BOTH, "touch") for name in ("before", "after", "normal")}


def verdict(name, row):
    group, case, view = (row[k] for k in ("group", "case", "view"))
    failed = (group, case, view)
    status = row["state"]
    if name == "before" or (name == "web-ab" and failed == ("B", "selection", "touch")):
        require(status == "no-report" and row["clues"] == ["closed", "uncaught"], "Missing first failure")
    elif name == "web-d" and failed == ("D", "clients", "touch"):
        require(status == "timeout" and row["clues"] == ["timeout", "uncaught"], "Missing timeout")
    elif name == "after":
        require(
            status == "failed"
            and row["nodeOutput"]
            and row["line"] == {"clients": 122, "selection": 49}[case]
            and row["failure"] == "start"
            and not row["clues"],
            "First error not preserved",
        )
    else:
        require(
            status == "passed" and row["exit"] == 0 and row["checks"] and row["nodeOutput"], "Review retry"
        )
        return
    require(row["exit"] != 0 and row["nodeExit"] == 1 and not row["checks"], "False control success")
    require(row["nodeOutput"] is (name == "after"), "Unexpected report")


def timing(events):
    ops, last, console = {}, {}, []
    for when, page, event, *data in replay_trace.check(events):
        if event == "request":
            ops[data[0]] = data[1]
        if event == "console":
            previous = last.get(page)
            if previous and previous[2] == "response":
                at, _, _, serial, status = previous
                console.append([when, page, ops[serial], serial, status, when - at])
            else:
                console.append([when, page])
        last[page] = when, page, event, *data
    return console


def review(base, name, row):
    key = "-".join(row[k] for k in replay.FIELDS)
    folder = base / name / "private"
    err = (folder / (key + ".err")).read_bytes()
    info = replay.diagnostics(err)
    require(
        info.keys() == {"nodeExit", "nodeOutput", "clues", "wrapperClues"}
        and all(row[k] == v for k, v in info.items()),
        "Changed exit clues",
    )
    for ext, label in [(".trace", "trace"), (".out", "raw")]:
        require(digest(folder / (key + ext)) == row[label], "Changed private observation")
    events = json.loads((folder / (key + ".trace")).read_bytes())
    console = timing(events)
    require(len(console) == row["errors"].get("console", 0), "Wrong console count")
    verdict(name, row)
    return {"input": key, "console": console, **({"events": events} if row["state"] != "passed" else {})}


def collect(root, directory, slots):
    config = ROOT / "integration/batches/022.json"
    require(digest(config) == LOCK, "Wrong source")
    runs, rows = replay_evidence.verified(
        directory, read_pins(config), root / "matrix", (root / name for name in slots)
    )
    info = runs["attempts"]
    require(
        runs["batch"] == ID and runs["pins"] == read_pins(config) and info.keys() == slots.keys(),
        "Mixed runs",
    )
    require(len({r["attempt"] for r in info.values()}) == len(info), "Repeated attempt")
    observed = {}
    for name, (groups, cases, views) in slots.items():
        rec = info[name]
        require(
            rec["source"] == digest(root / name / "run.json")
            and rec["journal"] == digest(root / name / "attempts.jsonl"),
            "Inputs changed",
        )
        tools = rec["tools"]
        files = {
            "paired.py",
            "replay.py",
            "replay_refresh.py",
            "replay_trace.mjs",
            "replay_trace.py",
            "rollup.py",
        }
        if name in CONTROL:
            files.add("waits_022.py")
        require(tools == {k: digest(Path(__file__).with_name(k)) for k in files}, "Unexpected driver")
        items = [r for r in rows if r["attempt"] == rec["attempt"]]
        want = list(product(groups, cases.split(), ["chromium"], views.split()))
        require(
            [tuple(r[k] for k in replay.FIELDS) for r in items] == want and len(want) == rec["count"],
            "Missing input",
        )
        observed[name] = [review(root, name, row) for row in items]
    require(sum(map(len, observed.values())) == len(rows), "Extra record")
    return {"observations": observed, "states": dict(Counter(r["state"] for r in rows))}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("private", type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    for directory, slots in [("paired", FIRST), ("waits", CONTROL)]:
        data = collect(args.private, ARCHIVE / directory, slots)
        proof = ARCHIVE / directory / "diagnostics.json"
        if args.export:
            with proof.open("x") as output:
                print(json.dumps(data, indent=2), file=output)
        require(json.loads(proof.read_bytes()) == data, "Mismatch")
        print(directory, data["states"])
