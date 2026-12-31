"""Cross-check the Goal browser requests against pinned 018 routes and paired receipts."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from batch import ROOT, git, require
import replay
import replay_evidence
import replay_trace
import rollup
from scripts.build.common import digest
import supplement_018_goal as dual
import supplement_018_goal_identity as identity

OPEN = ["H108", "H088", "H088"]
PEER = ["H020"] + OPEN * 2
ORDER = {
    "scope-revoke": PEER,
    "scope-preview": PEER + OPEN,
    "scope-details": PEER + OPEN[:2],
    identity.CASE: PEER + ["H075"] + OPEN + ["H088", "H088", "H021", "H020"] + OPEN,
}
KEYS = {route for seq in ORDER.values() for route in seq}
READS = ("H045", "H067", "H086")
READ_MARKS = ("H074", "H103")


def get_routes():
    raw = git(ROOT, "show", dual.fixed()["main"] + ":docs/product-inventory/contracts/web.jsonl")
    return {
        row["id"]
        for row in map(json.loads, raw.splitlines())
        if row["id"].startswith("H")
        and row["transport"]
        and all(route.startswith("GET ") for route in row["transport"])
    }


def reconnect_window(events, requests):
    """Bound H080 to the acknowledged reconnect and subsequent explicit chat selection."""
    windows = []
    start = None
    for n, (stamp, _, event, *values) in enumerate(events):
        if event == "response" and requests[values[0]] == "H075" and values[1] == 202:
            start = n, stamp
        if event == "request" and values[1] == "H108" and start:
            index, began = start
            nodes = []
            for instant, _, kind, *args in events[index + 1 : n]:
                if kind in ("request", "response", "failed") and requests[args[0]] in ("H073", "H080"):
                    nodes.append(
                        [
                            instant - began,
                            args[0],
                            requests[args[0]],
                            kind,
                            args[1] if kind == "response" else 0,
                        ]
                    )
            windows.append(dict(ms=stamp - began, reads=nodes))
            start = None
    return windows


def inspect(case, events, gets):
    """Use per-request identities. A response header followed by failure is not a successful read."""
    requested = {}
    replies = {}
    failed = set()
    for _, device, event, *args in replay_trace.check(events):
        require(device == 1, "Unexpected extra browser")
        if event == "request":
            requested[args[0]] = args[1]
        elif event == "response":
            replies[args[0]] = args[1]
        elif event == "failed":
            failed.add(args[0])
    order = []
    successful = Counter()
    other = []
    extra = []
    marks = Counter()
    for seq, route in requested.items():
        status = replies.get(seq, 0)
        expected = 202 if route == "H075" else 200
        if seq not in failed and status == expected:
            successful[route] += 1
        else:
            other.append(
                [seq, route, status, "failed" if seq in failed else "pending" if not status else "status"]
            )
        if route in KEYS:
            order.append(route)
        elif route in READ_MARKS:
            marks[route] += 1
        elif route not in gets:
            extra.append([seq, route])
    ok = (
        order == ORDER[case]
        and not extra
        and all(successful[k] for k in READS)
        and not any(route in KEYS for _, route, *_ in other)
        and all(marks[k] == successful[k] for k in READ_MARKS)
    )
    return dict(
        complete=ok,
        order=order,
        readHeaders={k: successful[k] for k in READS},
        readMarks=[marks[k] for k in READ_MARKS],
        incomplete=other,
        extra=extra,
        **({"reconnect": reconnect_window(events, requested)} if case == identity.CASE else {}),
    )


def collect(private, exported, gets, source, proofs):
    summary = json.loads((exported / "runs.json").read_bytes())
    matrix = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
    require(summary["batch"] == matrix["batch"] and summary["pins"] == dual.fixed(), "Wrong batch")
    require(set(summary["groups"]) == {"C", "D"}, "Expected C/D")
    for group, actual in summary["groups"].items():
        require(
            all(actual[k] == matrix["groups"][group][k] for k in ("run", "binarySha256", "frontendSha256")),
            "Wrong candidate",
        )
    originals = {}
    clients = set()
    for label, record in summary["attempts"].items():
        require(re.fullmatch(r"[a-zA-Z0-9_-]+", label), "Invalid run label")
        folder = private / label
        actual, rows = replay_evidence.collect(folder, summary["pins"], source, proofs)
        require(actual == record, "Wrong run")
        for row in rows:
            key = tuple(row[k] for k in ("attempt", *replay.FIELDS))
            require(key not in originals, "Duplicate run")
            originals[key] = row, folder / "private"
            if row["case"] == "clients" and row["state"] == "passed":
                clients.add((row["attempt"], row["group"], row["engine"], row["view"]))
    for line in (exported / "paired.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        attempt, case = row["attempt"], row["case"]
        key = tuple(row[k] for k in ("attempt", *replay.FIELDS))
        require(key in originals, "Missing or duplicate row")
        actual, folder = originals.pop(key)
        require(actual == row, "Wrong receipt")
        if case == "clients":
            continue
        require(
            case in ORDER
            and row["group"] in ("C", "D")
            and row["view"] in ("desktop", "touch")
            and row["engine"] in replay.paired.ENGINES,
            "Unknown profile",
        )
        fields = {k: row[k] for k in replay.FIELDS}
        name = folder / "-".join(fields.values())
        if "trace" not in row:
            require(row["state"] != "passed", "No transport trace")
            yield dict(attempt=attempt, **fields, state=row["state"], complete=False)
            continue
        trace = name.with_suffix(".trace")
        require(digest(trace) == row["trace"], "Replaced trace")
        events = json.loads(trace.read_bytes())
        require(len(events) == row["events"], "Event count")
        result = inspect(case, events, gets)
        if row["state"] == "passed":
            require((attempt, row["group"], row["engine"], row["view"]) in clients, "Missing client pilot")
            raw = name.with_suffix(".out")
            require(digest(raw) == row["raw"], "Replaced report")
            report = json.loads(raw.read_bytes())
            assess = identity.assess if case == identity.CASE else dual.assess
            require(not report.get("failed") and row["exit"] == 0 and assess(row, report), "Unproven pass")
            marker = "INT.goal.http.{}.{}.0".format(*result["readMarks"])
            require(row["checks"].count(marker) == 1, "Unexpected browser mutation")
        yield dict(attempt=attempt, **fields, state=row["state"], trace=row["trace"], **result)
    require(not originals, "Missing result")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("private", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("exported", nargs="+", type=Path)
    args = cli.parse_args()
    gets = get_routes()
    matrix = args.matrix.resolve(strict=True)
    source = replay_evidence.context(matrix, dual.fixed())
    proofs = {}
    for group in ("C", "D"):
        target, proof = replay_evidence.checked_group(matrix, source, group)
        proofs[group] = proof, rollup.tls_files(target / "frontend/dist")
    rows = [r for folder in args.exported for r in collect(args.private, folder, gets, source, proofs)]
    keys = {(r["attempt"], *(r[k] for k in replay.FIELDS)) for r in rows}
    require(rows and len(rows) == len(keys), "Unexpected repeated attempt")
    with args.output.open("x") as file:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=file)
    print(dict(Counter((row["state"], row["complete"]) for row in rows)))
    return int(any(r["state"] != "passed" or not r["complete"] for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
