"""Verify the separate 022 B attempt journals and record only Goal request counts and status."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from batch import ROOT, git, read_pins, require
from decision_022 import ID, LOCK
import plan_018
import plan_022
import plan_022_guard
import replay
import replay_evidence
import replay_trace
from scripts.build.common import digest

READS = ("H045", "H067", "H086", "H088")
MARKS = {"H074", "H103"}
GUARDS = plan_022_guard.CASES


def traffic(case, events, reads):
    """Track failed bodies separately from valid response headers. Never infer a native write."""
    require(case in plan_022.CASES or case in GUARDS, "Unknown Goal input")
    requests, headers, failed = {}, {}, set()
    sent, received = {}, {}
    for timestamp, device, kind, *data in replay_trace.check(events):
        require(device == 1, "Expected one Goal page")
        if kind == "request":
            requests[data[0]] = data[1]
            sent[data[0]] = timestamp
        elif kind == "response":
            headers[data[0]] = data[1]
            received[data[0]] = timestamp
        elif kind == "failed":
            failed.add(data[0])
    counts = Counter(requests.values())
    good = Counter()
    writes, incomplete = [], []
    for seq, route in requests.items():
        status = headers.get(seq, 0)
        if status == 200 and seq not in failed:
            good[route] += 1
        else:
            incomplete.append([seq, route, status, seq in failed])
        if route not in reads:
            writes.append([seq, route, status])
    guard = case in GUARDS
    expected = ["H020", "H107"] if guard else ["H020"]
    details = 6 if guard else 4 if case == "scope-revoke" else 2
    expected_order = ["H088"] * details
    if guard:
        # Initial plan and goal, reattachment, preview, user action, explicit refresh.
        expected_order.insert(-1, "H107")
    timeline = [
        [seq, route, sent[seq], received.get(seq), headers.get(seq)]
        for seq, route in requests.items()
        if route in {"H045", "H088", "H107"}
    ]
    return dict(
        reads={code: [counts[code], good[code]] for code in READS},
        timeline=timeline,
        writes=writes,
        incomplete=incomplete,
        matches=(
            [code for _, code, _ in writes if code not in MARKS] == expected
            and all(good[code] == counts[code] for _, code, _ in writes)
            and all(good[code] for code in READS)
            and [r for r in requests.values() if r in {"H088", "H107"}] == expected_order
            and good["H088"] == details
        ),
    )


def profile(row, report):
    if row["case"] == "clients":
        return True  # Both client viewports are already checked by rollup.verify.
    expected = (390, 844, "touch") if row["view"] == "touch" else (1360, 840, "mouse")
    actual = {(c["viewport"]["width"], c["viewport"]["height"], c["input"]) for c in report["checks"]}
    require(actual == {expected} and report["backend"] == "python", "Wrong result profile")
    case = row["case"]
    checks = row["checks"]
    services = [s["id"] for s in report.get("serviceChecks", [])]
    require([c["id"] for c in report["checks"]] + services == checks, "Wrong check sequence")
    if case == "scope-revoke":
        require(
            report["case"] == "revoke"
            and report["summary"] is False
            and services == ["FE13.goalScope.native"],
            "Expected actual revocation",
        )
        require(
            checks.count("FE8.H088.plan") == checks.count("FE8.H088.goal") == 2
            and {"FE13.goalScope.targets", "FE13.goalScope.edit", "FE13.goalScope.peer"} <= set(checks),
            "Missing second target or draft check",
        )
    elif case in plan_022.CASES:
        require("FE8.intents" in checks and "FE8.H088.goal" in checks, "Missing intent or Goal check")
        if case == "limit-proposal":
            require(
                all(
                    "FE8.limits.restored." + phase in checks
                    for phase in ("settled", "idle", "unknown", "partial")
                ),
                "Missing eligibility recovery",
            )
    return plan_018.assess(row, report)


def review(folder, rows, reads):
    pilots, result = set(), []
    for row in rows:
        trial = row["engine"], row["view"]
        case = row["case"]
        stem = "-".join(row[k] for k in replay.FIELDS)
        location = folder / "private" / stem
        passed = row["state"] == "passed"
        if passed or row["state"] == "extra-check-failed":
            raw = location.with_suffix(".out")
            require(digest(raw) == row["raw"], "Changed browser report")
            report = json.loads(raw.read_bytes())
            require(plan_018.assess(row, report) == passed, "Changed Goal verdict")
            if passed:
                require(profile(row, report), "Missing evidence")
        if case == "clients":
            if passed:
                pilots.add(trial)
            continue
        item = dict(attempt=row["attempt"], input=stem, state=row["state"], pilot=trial in pilots)
        if "trace" in row:
            trace = location.with_suffix(".trace")
            require(digest(trace) == row["trace"], "Changed trace")
            item.update(traffic(case, json.loads(trace.read_bytes()), reads))
        result.append(item)
    return result


def collect(matrix, exported, folders):
    config = ROOT / "integration/batches/022.json"
    require(digest(config) == LOCK, "Wrong 022 sources")
    pins = read_pins(config)
    runs, ledger = replay_evidence.verified(exported, pins, matrix, folders)
    require(runs["batch"] == ID and runs["groups"].keys() == {"B"}, "Wrong B")
    routes = git(ROOT, "show", pins["main"] + ":docs/product-inventory/contracts/web.jsonl")
    reads = {
        r["id"]
        for r in map(json.loads, routes.splitlines())
        if r["transport"] and all(t.startswith("GET ") for t in r["transport"])
    }
    observed = []
    for folder in folders:
        record = runs["attempts"][folder.name]
        rows = [row for row in ledger if row["attempt"] == record["attempt"]]
        tools = record["tools"]
        guard = "plan_022_guard.py" in tools
        driver = plan_022_guard if guard else plan_022
        for module in (driver, plan_018):
            path = Path(module.__file__)
            require(tools[path.name] == digest(path), "Review changed verifier")
        engines, views = (dict.fromkeys(row[k] for row in rows) for k in ("engine", "view"))
        inputs = product("B", ["clients", *driver.CASES], engines, views)
        require(
            rows and [tuple(row[k] for k in replay.FIELDS) for row in rows] == list(inputs), "Wrong input"
        )
        observed.extend(review(folder, rows, reads))
    return observed


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("exported", type=Path)
    cli.add_argument("folders", nargs="+", type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    items = collect(args.matrix.resolve(strict=True), args.exported, args.folders)
    path = args.exported / "requests.jsonl"
    text = "".join(json.dumps(item, separators=(",", ":")) + "\n" for item in items)
    if args.export:
        with path.open("x") as stream:
            stream.write(text)
    require(path.read_bytes() == text.encode(), "Changed traffic")
    print(dict(Counter((row["state"], row.get("matches")) for row in items)))
    raise SystemExit(int(not all(x["state"] == "passed" and x["pilot"] and x["matches"] for x in items)))
