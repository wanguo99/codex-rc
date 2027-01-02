"""Recheck original and instrumented 018 draft evidence without promoting an injected timeout."""

import argparse
from functools import cache
from itertools import product
import json
from pathlib import Path
import re

from batch import ROOT, require
from candidate_controls import bound
from evidence import checked_group, context
from message_states import unique
import priority_018_results as priority
import replay
import replay_evidence
import replay_trace
import rollup
from scripts.build.common import digest
import supplement_018_reconnect as probe
import supplement_018_reconnect_detail as detail
import supplement_018_reconnect_cancel as cancel
import supplement_018_reconnect_first as exact
from supplement_018_goal_traffic import get_routes, reconnect_window

BASE = ROOT / "docs/acceptance/018"
PUBLIC = BASE / "paired"
POST = {"H063", "H075", "H096", "H101", "H069", "H092"}
FOCUS = POST | {"H020", "H045", "H056", "H079", "H073", "H074", "H086", "H080", "H102"}
transport = bound(priority.transport, WRITES=POST, FOCUS=FOCUS)
ROUNDS = ("same", "changed")
NORMAL = [("H063", 200, None), ("H075", 202, None)] * 2
COUNTS = ["ssh", "threadStart", "turnStart", "steer", "allTurns", "changedAccount", "verified"]


@cache
def reads():
    return get_routes()


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def native(raw):
    matches = [line for line in raw.splitlines() if line.startswith(b"INT draft ")]
    if not matches:
        return None
    require(
        len(matches) == 1 and re.fullmatch(rb"INT draft(?: [0-9]{1,6}){7}", matches[0]),
        "Invalid native totals",
    )
    return dict(zip(COUNTS, map(int, matches[0].split()[2:]), strict=True))


def actions(checks, label):
    presses = []
    prefix = "INT.press." + label + "."
    for value in checks:
        if not value.startswith(prefix):
            continue
        kind, fields = value.removeprefix(prefix).split(".")
        stats = list(map(int, fields.split(":")))
        require(
            kind
            in {"click", "touchstart", "touchend", "dom", "pointerdown", "pointerup", "pointercancel", "end"}
            and len(stats) == 11,
            "Bad touch observation",
        )
        presses.append([kind, *stats])
    tags = [
        s.removeprefix("INT.tap." + label + ".") for s in checks if s.startswith("INT.tap." + label + ".")
    ]
    fields = [
        t.split(".")
        for t in tags
        if t.startswith(
            ("done.", "reconnect.", "opening.", "details.", "closeDetails.", "closePanel.", "settings.")
        )
    ]
    require(
        len({f for _, f, _ in fields}) == len(fields) and len({s for s, _, _ in fields}) <= 1,
        "Mixed tap records",
    )
    values = {k: int(v) for _, k, v in fields}
    click = [p for p in presses if p[0] == "click" and p[-3] == 1]
    return dict(
        connects=probe.counts(checks, label),
        details=values,
        step=fields[0][0] if fields else None,
        epoch="INT.epoch." + label in checks,
        trustedHit=len(click) == 1 and click[0][-2:] == [1, 1],
        centers=[p[6] for p in presses if p[0] == "dom" and p[3]],
    )


def validate(row, prior, *, earlier=False):
    require(row["state"] == "passed" and row["exit"] == row["nodeExit"] == 0, "Missing original verdict")
    require([k for k in row["checks"] if not k.startswith("INT.")] == prior, "Changed draft checkpoint order")
    require([tuple(w[3:]) for w in row["writes"]] == NORMAL, "Wrong real write sequence")
    require(row["http"].get("H079", {}).get("200", 0) >= 4, "Missing detail replies")
    require(
        row["http"]["H020"] == {"200": 1}
        and set(row["http"]["H074"]) == {"200"}
        and len(row["windows"]) == 2,
        "Missing login, preference save or authorization window",
    )
    if earlier:
        require("native" not in row, "No counters in historical runs")
        return
    require("native" in row and "rounds" in row, "Missing independent observations")
    require(probe.assess(row, {}), "Missing controlling click or binding")
    require(row["native"] == dict(zip(COUNTS, [3, 0, 0, 0, 0, 1, 1], strict=True)), "Wrong native calls")
    details_requests = [e for e in row["sequence"] if e[2] == "request" and e[4] == "H079"]
    cursor = 0
    for label in ROUNDS:
        point = row["rounds"][label]
        details = point["details"]
        require(point["trustedHit"] and point["epoch"] and point["step"] == "done", "Wrong click or epoch")
        require(
            details["before"] >= 1
            and details["after"] == point["connects"]["following"] == 1
            and details["before"] == point["connects"]["reads"] + 1
            and details["matched"] == 1
            and details["sent"] == 0,
            "Unmatched H079 response",
        )
        cursor += details["before"]
        require(cursor < len(details_requests), "Missing H079")
        request = details_requests[cursor]
        replies = [
            e for e in row["sequence"] if e[1] == request[1] and e[3] == request[3] and e[2] != "request"
        ]
        require(
            len(replies) == 1 and replies[0][2] == "response" and replies[0][4] == 200,
            "No successful correlated status",
        )
        cursor += details["after"]
    require(cursor == len(details_requests), "Unattributed status request")


def interrupted_detail(row, *, strict):
    point = row["rounds"]["same"]
    detail_click = point["details"]
    counts = point["connects"]
    require(
        point["trustedHit"]
        and counts["taps"] == counts["after"] == counts["opens"] == 1
        and counts["before"] == 0
        and counts["reads"] + 1 == detail_click["before"]
        and detail_click["after"] == counts["following"] == 2
        and detail_click["sent"] == 0,
        "Wrong detail operation boundary",
    )
    statuses = [e for e in row["sequence"] if e[2] == "request" and e[4] == "H079"]
    start = detail_click["before"]
    require(len(statuses) > start + 1, "Missing initial detail or retry")
    first, subsequent = statuses[start : start + 2]

    def terminal(request):
        return [e for e in row["sequence"] if e[1] == request[1] and e[3] == request[3] and e[2] != "request"]

    (stopped,) = terminal(first)
    (received,) = terminal(subsequent)
    require(
        stopped[2] == "failed"
        and received[2] == "response"
        and received[4] == 200
        and stopped[0] < subsequent[0]
        and row["http"]["H079"].get("failed") == 1,
        "Missing rejected first read or real retry",
    )
    require(
        point["epoch"] is (not strict)
        and detail_click["matched"] == int(not strict)
        and point["step"] == ("details" if strict else "done")
        and ("FE6.2.reconnect.same" in row["checks"]) != strict
        and "FE6.2.disconnect.same" in row["checks"]
        and "INT.first.same" not in row["checks"],
        "Incorrect status request received credit",
    )
    return dict(
        first=first[3],
        firstOutcome=stopped[2],
        retry=subsequent[3],
        retryStatus=received[4],
        retryDelayMs=subsequent[0] - stopped[0],
        acceptedRetryAsFirst=not strict,
    )


def control(row, fault):
    if fault == "H079":
        require(
            row["state"] == "extra-check-failed"
            and row["nodeExit"] == row["exit"] == 0
            and row["nodeOutput"]
            and row["native"] == dict(zip(COUNTS, [3, 0, 0, 0, 0, 1, 1], strict=True))
            and [tuple(w[3:]) for w in row["writes"]] == NORMAL
            and probe.assess(row, {}),
            "Expected a later response to satisfy the historical wait",
        )
        return interrupted_detail(row, strict=False)
    require(
        row["state"] == "failed"
        and row["exit"] != 0
        and row["nodeExit"] != 0
        and row["nodeOutput"]
        and row["reason"] == "timeout",
        "Negative control must time out with a report",
    )
    writes = [tuple(w[3:]) for w in row["writes"]]
    require(
        fault in {"H075", "first"} and row["native"] == dict(zip(COUNTS, [2, 0, 0, 0, 0, 0, 0], strict=True)),
        "Wrong failure profile or native counts",
    )
    if fault == "first":
        require(
            writes == NORMAL[:2]
            and not row["rounds"]["changed"]["step"]
            and not {"W15-104.restore", "FE6.2.noReplay"} & set(row["checks"]),
            "Incorrect timeout boundary",
        )
        return interrupted_detail(row, strict=True)
    require(
        len(writes) == 4
        and writes[:3] == NORMAL[:3]
        and writes[3][:2] == ("H075", None)
        and type(writes[3][2]) is int,
        "Expected only the second reconnect to fail",
    )
    first, second = (row["rounds"][label] for label in ROUNDS)
    require(
        first["epoch"]
        and first["step"] == "done"
        and second["step"] == "reconnect"
        and not second["epoch"]
        and second["trustedHit"]
        and second["connects"] == dict(prior=1, before=0, after=1, taps=1, opens=0, reads=0, following=0)
        and second["details"]["sent"] == 0,
        "Missing disconnected state",
    )
    require(
        {"W15-104.restore", "FE6.2.disconnect.changed"} <= set(row["checks"])
        and not {"W15-108.active", "W15-108.saved", "FE6.2.noReplay"} & set(row["checks"]),
        "Wrong execution boundary",
    )


def cancellation(row):
    require(cancel.assess(row, {}), "Missing cancellation diagnostics")
    counts = {}
    for label in row["checks"]:
        if not label.startswith("INT.cancel."):
            continue
        _, _, route, *values = label.split(".")
        scope, total, missing, aborted, different, pending, complete, cancelled, failed = map(int, values)
        require(
            total == pending + complete + cancelled + failed == sum(row["http"][route].values()),
            "Mismatched read count",
        )
        require(0 <= missing + aborted + different <= scope, "Mismatched signals")
        require(
            cancelled + failed == sum(v for key, v in row["http"][route].items() if key.endswith("failed")),
            "Mismatched network failures",
        )
        counts[route] = dict(
            signals=scope,
            unavailable=missing,
            abort=aborted,
            otherSignal=different,
            requests=total,
            pending=pending,
            complete=complete,
            browserAbort=cancelled,
            otherFailure=failed,
        )
    return counts


def expand(folder, row, observed):
    path = folder / "private" / "-".join(rollup.identity(row))
    if "trace" in row:
        file = path.with_suffix(".trace")
        require(digest(file) == row["trace"], "Changed trace")
        events = replay_trace.check(read(file), successful=row["state"] == "passed")
        row.update(transport(events))
        if row["case"] in {"draft", *exact.CASES}:
            requests = {e[3]: e[4] for e in events if e[2] == "request"}
            row["nonReads"] = [route for route in requests.values() if route not in reads()]
            if row["state"] == "passed":
                require(set(row["nonReads"]) == {"H020", "H074", "H063", "H075"}, "Unexpected draft write")
            row["windows"] = reconnect_window(events, requests)
            keys = {(e[1], e[3]) for e in events if e[2] == "request" and e[4] in POST | {"H079"}}
            row["sequence"] = [
                e for e in events if e[2] in {"request", "response", "failed"} and (e[1], e[3]) in keys
            ]
    if row["case"] == "clients":
        if row["state"] == "passed":
            require(
                priority.additional("clients", "touch", read(path.with_suffix(".out")), row),
                "Unexpected pilot",
            )
        return
    require(row["case"] in {"draft", *exact.CASES} and row["view"] == "touch", "Unexpected draft case")
    if row.get("raw"):
        out = path.with_suffix(".out")
        require(digest(out) == row["raw"], "Changed draft report")
        if row.get("nodeOutput"):
            devices = {
                (c["input"], c["viewport"]["width"], c["viewport"]["height"]) for c in read(out)["checks"]
            }
            require(devices == {("touch", 390, 844)}, "Wrong input or viewport")
        if observed:
            err = path.with_suffix(".err")
            info = err.read_bytes()
            require(all(row[k] == v for k, v in replay.diagnostics(info).items()), "Changed child results")
            row.update(
                native=native(info), stderr=digest(err), rounds={k: actions(row["checks"], k) for k in ROUNDS}
            )


def earlier(root, source, proofs):
    public = read(PUBLIC / "runs.json")
    original = list(map(json.loads, (PUBLIC / "paired.jsonl").read_bytes().splitlines()))
    require(
        public["batch"] == source[0]["batch"] and public["pins"] == probe.fixed(),
        "Older group on another source",
    )
    rows = []
    for name, group in (("touch-B", "B"), ("touch-CD", "D")):
        folder = root / name
        run, records = replay_evidence.collect(folder, probe.fixed(), source, proofs)
        require(
            run == public["attempts"][name]
            and records == [row for row in original if row["attempt"] == run["attempt"]],
            "Changed prior evidence",
        )
        (row,) = [r for r in records if r["group"] == group and r["case"] == "draft"]
        expand(folder, row, False)
        validate(row, row["checks"], earlier=True)
        rows.append(row)
    require(
        rows[0]["checks"] == rows[1]["checks"] and len(rows[0]["checks"]) == 25, "Prior pair disagreement"
    )
    return rows


def collect(folder, source, proofs, prior, fault=None, diagnostic=None):
    run, rows = replay_evidence.collect(folder, probe.fixed(), source, proofs)
    groups = diagnostic or ("B" if fault else "BD")
    engines = (
        cancel.ENGINES[diagnostic]
        if diagnostic
        else ["chromium"]
        if fault
        else ["chromium", "firefox", "webkit"]
    )
    cases = ("clients", *exact.CASES) if fault == "first" else ("clients", "draft")
    expected = list(product(groups, cases, engines, ["touch"]))
    require([rollup.identity(r) for r in rows] == expected, "Wrong input sequence")
    module = cancel if diagnostic else {"H079": detail, "first": exact}.get(fault, probe)
    driver = Path(module.__file__)
    files = {
        driver.name,
        "replay.py",
        "paired.py",
        "rollup.py",
        "replay_trace.py",
        "replay_trace.mjs",
        "replay_refresh.py",
    }
    require(
        run["tools"] == {name: digest(driver.with_name(name)) for name in files}, "Unexpected driver version"
    )
    for row in rows:
        expand(folder, row, True)
        if row["case"] == "clients":
            continue
        if fault and row["case"] != "draft-first":
            observation = control(row, fault)
            if observation:
                row["interruption"] = observation
        elif row["state"] == "passed":
            validate(row, prior)
            if row["case"] == "draft-first":
                require(exact.assess(row, {}), "Missing exact identity comparison")
            if diagnostic:
                row["cancellation"] = cancellation(row)
    return dict(**run, rows=rows, injected=fault, diagnostic=diagnostic)


def export(root, observed, interrupted, missing, cancel_b, cancel_d, first):
    matrix = root / "matrix"
    source = context(matrix, probe.fixed())
    packed = read(BASE / "matrix.json")
    require(packed["batch"] == source[0]["batch"], "Different 018 build")
    proofs = {}
    for g in "BCD":
        target, proof = checked_group(matrix, source, g)
        require(proof == packed["groups"][g], "Different group build")
        proofs[g] = proof, rollup.tls_files(target / "frontend/dist")
    originals = earlier(root, source, proofs)
    checks = originals[0]["checks"]
    runs = [
        collect(folder, source, proofs, checks, fault)
        for folder, fault in ((observed, None), (interrupted, "H075"), (missing, "H079"))
    ]
    runs.extend(
        collect(folder, source, proofs, checks, diagnostic=g)
        for folder, g in ((cancel_b, "B"), (cancel_d, "D"))
    )
    runs.append(collect(first, source, proofs, checks, "first"))
    require(len({r["attempt"] for r in [*originals, *runs]}) == 8, "Reused evidence")
    return dict(
        batch=packed["batch"],
        pins=probe.fixed(),
        groups={g: {k: proofs[g][0][k] for k in replay_evidence.PROOF} for g in "BD"},
        earlier=originals,
        attempts=runs,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("root", "observed", "interrupted", "missing", "cancel_b", "cancel_d", "first", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    data = export(
        *(
            p.resolve(strict=True)
            for p in [
                args.root,
                args.observed,
                args.interrupted,
                args.missing,
                args.cancel_b,
                args.cancel_d,
                args.first,
            ]
        )
    )
    with args.output.open("x") as stream:
        print(json.dumps(data, sort_keys=True, indent=2), file=stream)
    ok = all(
        row["state"] == "passed"
        for run in data["attempts"]
        for row in run["rows"]
        if not run["injected"] or row["case"] in {"clients", "draft-first"}
    )
    raise SystemExit(int(not ok))
