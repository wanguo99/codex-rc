"""Bind INT-040 historical and instrumented rows to their own builds and operation windows."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
from decision_service_results import load
from preflight_probe_report import exact
import rank_read_origin as driver
import rank_read_origin_marker as gate
import rank_read_origin_active as split
import replay_evidence
import replay_trace
from scripts.build.common import digest

DOC = ROOT / "docs/acceptance"
REPORT = DOC / "023/rank-read-origin.json"
SPLIT = REPORT.with_name("rank-read-origin-active.json")
PRIOR = {
    "018": {"ranks-reads": "supplement", "invalid-reads": "additional", "repeat-rank-reads": "order-check"},
    "019": {"ranks-reads": "supplement", "extra-rank-reads": "order-check"},
}
FILES = ("SessionWorkspace", "sessionPreferences")
# UTF-16 columns are one-based. Firefox locates the call parenthesis for a direct function call.
SITES = {
    "018": (360666, 998, 451773, 453426, 2424),
    "019": (358069, 1106, 450163, 451801, 2410),
}
MODES = (*driver.MODES, "marker")
ENDPOINTS = {"H045", "H052", "H070", "H073", "H080", "H114"}


def assets(matrix, number):
    folder = matrix / "output/config-rust-backend-origin-frontend/target/frontend/dist/assets"
    scripts = {}
    for name in FILES:
        (path,) = folder.glob(name + "-*.js")
        scripts[name] = path
    workspace = scripts[FILES[0]].read_text().split("\n")[1].encode("utf-16-le")
    prefs = scripts[FILES[1]].read_text().split("\n")[0].encode("utf-16-le")
    adapter, store, active, page, save = SITES[number]
    for line, offset, marker in (
        (workspace, adapter, "readPreferences("),
        (prefs, store, "readPreferences("),
        (workspace, active, "pull(h,"),
        (workspace, page, "pull(v,"),
        (prefs, save, "O({target:e,epoch:t},0,!0)" if number == "018" else "N(e,void 0,!!o)"),
    ):
        require(line[(offset - 1) * 2 :].startswith(marker.encode("utf-16-le")), "Changed caller site")
    if number == "019":
        require(
            prefs[2 * (1762 - 1) :].startswith("N(o)".encode("utf-16-le"))
            and prefs[: 2 * (1762 - 1)].endswith("w.get(s)!==n&&".encode("utf-16-le")),
            "Review changed newer-marker branch",
        )
    return {name: digest(path) for name, path in scripts.items()}


def classify(number, engine, frames):
    ws, pref = FILES
    adapter, store, active, page, save = SITES[number]
    exact(frames[:2], [[ws, 2, adapter], [pref, 1, store]], "Changed preference path")
    require(len(frames) >= 3, "No caller")
    caller = frames[2]
    if number == "019" and engine == "firefox" and caller == [pref, 1, 1762]:
        return "newer"
    for label, site in (
        ("active", [ws, 2, active]),
        ("page", [ws, 2, page]),
        ("save", [pref, 1, save + int(engine == "firefox")]),
    ):
        if site == caller:
            return label
    raise ValueError("Unrecognized caller")


def windows(row, events):
    """One W09 mutation per PATCH. Preserve reads outside the original fulfillment window."""
    req = {}
    seen = {}
    writes = []
    traffic = []
    groups = [[]]
    for i, (ms, device, kind, *value) in enumerate(replay_trace.check(events)):
        require(
            device == 1 and kind not in {"pageerror", "crash", "socketerror", "console"},
            "Unexpected boundary",
        )
        if kind == "framereceived":
            traffic.append([ms, "frame"])
        if kind == "request" and value[1] in ENDPOINTS:
            sequence, tag = value
            req[sequence] = (i, tag)
            traffic.append([ms, tag, sequence])
            if tag == "H114":
                writes.append(sequence)
                groups.append([])
            elif tag == "H073":
                groups[-1].append(sequence)
        if kind in {"failed", "response"} and value[0] in req:
            sequence = value[0]
            require(kind == "response" and value[1] == 200, "HTTP rejection")
            seen[sequence] = i
            traffic.append([ms, "ok", sequence])
    require(set(seen) == set(req) and 1 <= len(writes) <= 13, "Missing response or mutation")
    passed = row["state"] == "passed"
    failure = None if passed else row["failure"]
    require(
        row["state"] in {"passed", "failed"} and row["exit"] == row["nodeExit"] == int(not passed),
        "Wrong outcome",
    )
    require(
        (passed and len(writes) == 13)
        or (not passed and failure == f"W09-{225 + len(writes)}" and row["reason"] == "assertion"),
        "Different boundary",
    )
    tags = ["FE4.receipt.start"]
    counts = {}
    for j, seq in enumerate(writes, 1):
        mutation = f"W09-{225 + j}"
        note = row["checks"][len(tags) + 1]
        match = re.fullmatch(rf"INT\.ranks\.reads\.{mutation}\.([1-9])\.([1-9])\.1\.1\.1", note)
        require(match, "Missing target counts, reply equality or single write")
        count = list(map(int, match.groups()))
        require((count == [1, 1]) == (mutation != failure), "Unexpected read count")
        require(
            len(groups[j]) == sum(count) and all(req[s][0] > seen[seq] for s in groups[j]),
            "Ambiguous read window",
        )
        counts[mutation] = count
        tags.extend(["FE4.receipt.wire." + mutation, note])
        if mutation != failure:
            tags.append(mutation)
    if passed:
        tags.append("FE3.account.scope")
    exact(row["checks"], tags, "Wrong completed steps")
    # Keep the initial window and both requested mutations up to the next write.
    if len(writes) > 2:
        traffic = traffic[: next(i for i, ev in enumerate(traffic) if ev[1:] == ["H114", writes[2]])]
    return dict(mutations=len(writes), counts=counts, initial=len(groups[0]), traffic=traffic)


def late(traffic, requested, *, active=False):
    """Verify delivery in the browser transport independently of the gate in the fixture."""
    starts = [i for i, event in enumerate(traffic) if event[1] == "H114"]
    history = [v[2] for v in traffic if v[1] == "H080"]
    require(len(starts) >= requested and len(history) == 4, "No second catalog per target")
    ok = {v[2]: i for i, v in enumerate(traffic) if v[1] == "ok"}
    reads = [v[2] for v in traffic[starts[requested - 1] :] if v[1] == "H073"]
    require(len(reads) >= 2, "Missing write reread")
    boundary = max(ok[key] for key in reads[:2])
    if active:
        projections = [v[2] for v in traffic if v[1] == "H052"]
        require(len(projections) == 4 and requested == 1, "Expected split Firefox control")
        # The other H080 starts only after its own H052 has been delivered.
        first = min(ok[key] for key in reads[:2])
        later = [key for key in projections[2:] if ok[key] > first]
        require(len(later) == 1, "Need one late active projection")
        require(ok[history[2]] > first, "No delayed H080")
        pair = [traffic[ok[key]][0] for key in [later[0], history[2]]]
        return dict(
            afterFirst=[ms - traffic[first][0] for ms in pair],
            afterBoth=[ms - traffic[boundary][0] for ms in pair],
        )
    require(all(boundary < ok[key] for key in history[2:]), "History did not arrive after both reads")
    return [traffic[ok[key]][0] - traffic[boundary][0] for key in history[2:]]


def capture(number, engine, path, events, summary, mode):
    observed = load(path)
    require(
        set(observed) == {"calls", "markers", "history", "reads", "control"}
        and observed["control"] is (mode != "natural"),
        "Wrong probe",
    )
    submitted = 0
    reads = 0
    markers = 0
    expected = []
    for _, _, kind, *value in events:
        if kind == "request" and value[1] == "H114":
            submitted += 1
            expected.append(["write", submitted])
        if kind == "request" and value[1] == "H073":
            reads += 1
            expected.append(["read", reads])
        if kind == "framereceived":
            markers += 1
            expected.append(["message", markers])
    actual = observed["history"]
    # A frame may arrive after the last H073 while Playwright is reading the response bodies.
    # Retain its wire event. Never infer a preference marker for an uncaptured payload.
    wire = [r for r in actual if r[0] not in {"finished", "held", "release"}]
    count = len(observed["markers"])
    exact(wire, expected[: len(wire)], "Detached wire observer")
    require(
        len(observed["reads"]) == reads
        and count <= markers
        and all(k == "message" for k, _ in expected[len(wire) :]),
        "Missing correlated evidence",
    )
    if count < markers:
        require(
            expected[-(markers - count) :] == [["message", i + 1] for i in range(count, markers)],
            "Unobserved interior frame",
        )
        require(
            actual.index(["finished", reads])
            < next((i for i, r in enumerate(actual) if r == ["message", count + 1]), len(actual)),
            "Missing frame before completion",
        )
    exact(sorted(r[1] for r in actual if r[0] == "finished"), list(range(1, reads + 1)), "Missing completion")
    for marker in observed["markers"]:
        require(
            len(marker) == 2 and all(type(v) is int and 1 <= v <= 14 for v in marker), "Unexpected marker"
        )
    holds = [r for r in actual if r[0] in {"held", "release"}]
    require(all(len(r) == 2 and type(r[1]) is int and 0 <= r[1] <= 13 for r in holds), "Unexpected hold")
    require(
        Counter(k for k, _ in holds) == ({"held": 2, "release": 2} if mode != "natural" else {}),
        "Incomplete delivery control",
    )
    interval = []
    if mode != "natural":
        requested = 2 if engine == "chromium" else 1
        require(all(j == requested for k, j in holds if k == "release"), "Wrong controlled key")
        interval = late(summary["traffic"], requested, active=mode == "active")
        r = actual.index(["release", requested])
        require(
            any(k == "finished" for k, _ in actual[actual.index(["write", requested]) + 1 : r]),
            "Early history release",
        )
    records = [[]]
    actions = []
    at = 0
    for call in observed["calls"]:
        if call == ["key"]:
            actions.append("key")
            continue
        if call == ["write"]:
            actions.append("write")
            records.append([])
            continue
        kind, side, frames = call
        require(kind == "read" and type(side) is int and side in (0, 1), "Unmapped target")
        who = classify(number, engine, frames)
        exact(observed["reads"][at], [side, len(records)], "Unexpected target or CAS")
        records[-1].append([side, who])
        actions.append("read")
        at += 1
    exact(
        actions,
        [
            s
            for kind, _ in expected
            for s in (["key", "write"] if kind == "write" else [kind] if kind == "read" else [])
        ],
        "Missing key or wrong request order",
    )
    require(
        len(records) == submitted + 1 and len(records[0]) == summary["initial"] and at == reads,
        "Missing key or startup read",
    )
    for j, group in enumerate(records[1:], 1):
        totals = [sum(entry[0] == side for entry in group) for side in (0, 1)]
        exact(totals, summary["counts"][f"W09-{225 + j}"], "Scope or count mismatch")
        exact(group[:2], [[0, "save"], [1, "save"]], "Wrong forced readback")
    return dict(
        observer=digest(path),
        cas=[n for _, n in observed["reads"]],
        markers=observed["markers"],
        delivery=holds,
        afterReadMs=interval,
        byKey=records,
        lateFrames=markers - count,
    )


def delay(observed, record):
    arrivals = observed["arrivals"]
    require(
        2 <= len(arrivals) <= len(record["markers"]) + record["lateFrames"]
        and all(type(x) is int and 0 <= x <= 2 for x in arrivals)
        and arrivals[0] == 0
        and sorted(arrivals) == arrivals
        and record["markers"][:2] == [[1, 1], [2, 2]],
        "Missing initial or newer marker",
    )
    exact(
        observed,
        dict(
            arrivals=arrivals,
            keys=record["mutations"],
            released=len(arrivals) - 1,
            boundary=min(record["mutations"], 3),
        ),
        "Marker release changed",
    )
    return observed


def original_observer():
    # The initial launcher passed a list to order_023.launch. Its post-run .keys() check failed
    # after the isolated process completed. Only the inactive hold option changed in the JS.
    py = Path(driver.__file__).read_bytes().replace(b"JOBS={args.mode: True}", b"JOBS=[args.mode]")
    js = (
        driver.PROBE.read_bytes()
        .replace(b"selected forced readback", b"first forced readback")
        .replace(b"writes === (process.env.PLAYWRIGHT_BROWSER === 'chromium' ? 2 : 1)", b"writes > 0")
    )
    return dict(driver=sha256(py).hexdigest(), probe=sha256(js).hexdigest(), mode="natural")


def rows_for(number, root, run):
    config = driver.source(root / "matrix")
    require(config.stem == number, "Wrong candidate")
    pins = read_pins(config)
    archive = load(DOC / number / "matrix.json")
    historical = {} if set(run) == {"active"} else {k: root / k for k in PRIOR[number]}
    require(set(run) in (set(MODES), {"active"}), "Incomplete controls")
    source = historical | {k: run[k] / k for k in run}
    payload = replay_evidence.render(pins, root / "matrix", source.values())
    evidence = json.loads(payload["runs.json"])
    require(evidence["batch"] == archive["batch"], "Wrong batch")
    exact(
        evidence["groups"]["C"],
        {k: archive["groups"]["C"][k] for k in replay_evidence.PROOF},
        "Different service",
    )
    entries = list(map(json.loads, payload["paired.jsonl"].splitlines()))
    profiles = {}
    for slot, folder in source.items():
        attempt = evidence["attempts"][slot]
        rows = [r for r in entries if r["attempt"] == attempt["attempt"]]
        meta = dict(attempt=attempt["attempt"], journal=attempt["journal"], source=attempt["source"])
        engines = {"marker": ["chromium"], "active": ["firefox"]}.get(slot, driver.ENGINES)
        if slot in PRIOR[number]:
            prior = DOC / number / PRIOR[number][slot]
            exact(load(prior / "runs.json")["attempts"][slot], attempt, "Changed original attempt")
            archived = [
                v
                for v in map(json.loads, (prior / "paired.jsonl").read_text().splitlines())
                if v["attempt"] == attempt["attempt"]
            ]
            exact(rows, archived, "Changed previous result")
        else:
            require(
                len(rows) == 2 * len(engines)
                and [r["engine"] for r in rows[: len(engines)]] == engines
                and all(
                    r["case"] == "clients"
                    and r["group"] == "C"
                    and r["view"] == "desktop"
                    and r["state"] == "passed"
                    for r in rows[: len(engines)]
                ),
                "Pilot missing",
            )
            observer = load(folder.parent / "observer.json")
            old = number == "018" and slot == "natural" and observer == original_observer()
            if not old:
                exact(
                    observer,
                    dict(driver=digest(Path(driver.__file__)), probe=digest(driver.PROBE), mode=slot),
                    "Wrong observer",
                )
            require(attempt["tools"]["rank_read_origin.py"] == observer["driver"], "Wrong launcher")
            meta.update(pilots=[r["raw"] for r in rows[: len(engines)]], observer=observer, outerError=old)
            if slot == "active":
                sig = load(folder.parent / "active.json")
                exact(sig, split.signature(), "Changed active probe")
                meta.update(activeObserver=sig)
            if slot == "marker":
                extra = load(folder.parent / "marker.json")
                exact(extra, gate.marker(), "Wrong marker observer")
                meta.update(markerObserver=extra)
        browsers = {}
        for row in rows:
            if (row["group"], row["case"], row["view"]) != ("C", "ranks-reads", "desktop"):
                continue
            engine = row["engine"]
            name = folder / "private" / f"C-ranks-reads-{engine}-desktop.trace"
            events = load(name)
            require(engine not in browsers and row["trace"] == digest(name), "Changed rank trace")
            record = windows(row, events)
            record.update(
                browser=row["browser"],
                state=row["state"],
                raw=row["raw"],
                trace=row["trace"],
                failure=row.get("failure"),
            )
            if slot in run:
                record.update(
                    capture(number, engine, name.with_suffix(".trace.origin"), events, record, slot)
                )
                if slot == "marker":
                    record["delay"] = delay(load(name.with_suffix(".trace.marker")), record)
                    record["gate"] = digest(name.with_suffix(".trace.marker"))
            browsers[engine] = record
        require(browsers and (slot not in run or list(browsers) == engines), "Wrong input coverage")
        profiles[slot] = dict(**meta, engines=browsers)
    return dict(
        batch=evidence["batch"],
        pins=pins,
        build=evidence["groups"]["C"],
        assets=assets(root / "matrix", number),
        sites=SITES[number],
        runs=profiles,
    )


def report(roots, naturals, held, markers):
    result = {}
    for num, root, natural, control, marker in zip(PRIOR, roots, naturals, held, markers, strict=True):
        result[num] = rows_for(num, root, {"natural": natural, "held": control, "marker": marker})
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("roots", "natural", "held", "marker", "active"):
        cli.add_argument("--" + name, type=Path, nargs=2, required=name == "roots")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    inputs = (args.natural, args.held, args.marker)
    if args.active:
        require(not any(inputs), "Separate the two exports")
        data = {
            number: rows_for(number, root, {"active": run})
            for number, root, run in zip(PRIOR, args.roots, args.active, strict=True)
        }
    else:
        require(all(inputs), "Missing reads or gate control")
        data = report(args.roots, *inputs)
    if args.output:
        with args.output.open("x") as stream:
            print(json.dumps(data, separators=(",", ":")), file=stream)
    else:
        exact(load(SPLIT if args.active else REPORT), data, "Changed INT-040 measurements")
    counts = Counter(
        (n, k not in PRIOR[n], r["state"])
        for n, item in data.items()
        for k, slot in item["runs"].items()
        for r in slot["engines"].values()
    )
    print(counts)
    raise SystemExit(
        int(
            any(current and state != "passed" for _, current, state in counts)
            or any(s.get("outerError") for candidate in data.values() for s in candidate["runs"].values())
        )
    )
