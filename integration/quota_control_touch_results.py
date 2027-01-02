"""Separate a request without a terminal event from an actual post-navigation response."""

import argparse
import json
from pathlib import Path

from batch import read_pins, require
from order_023_seen_results import read
from preflight_probe_report import exact
import quota_control_touch as control
import quota_navigation_results as base
import replay_evidence
import replay_trace
from scripts.build.common import digest


def controls(records):
    all_reads = {}
    ack = None
    sends = []
    for time, device, kind, *values in replay_trace.check(records):
        require(device == 1, "Wrong device")
        if kind == "request":
            if values[1] == "H096":
                sends.append(values[0])
            if values[1] == "H086":
                all_reads[values[0]] = dict(request=values[0], start=time)
        if kind == "response" and values[0] in sends:
            require(values[1] == 200 and ack is None, "Unexpected send response")
            ack = time
        if kind in {"response", "failed"} and values[0] in all_reads:
            row = all_reads[values[0]]
            if kind == "response":
                row.update(headers=time, status=values[1])
            else:
                row.update(failed=time)
    require(len(sends) == 1 and ack is not None, "Missing or repeated send")
    return ack, list(all_reads.values())


def review(trace, fresh):
    ack, reads = controls(read(trace))
    rows = [r for r in reads if r["start"] > ack]
    result = dict(ack=ack, control=rows)
    if not fresh:
        require(len(rows) == 1 and set(rows[0]) == {"request", "start"}, "Review original incomplete read")
        return result
    tags = set(base.PAGE)
    for i, row in enumerate(reads, 1):
        tags.update({f"request{i}", f"requestfailed{i}", f"requestfinished{i}", f"status200_{i}"})
    page, wire = Path(str(trace) + ".page"), Path(str(trace) + ".wire")
    events = base.markers(page, tags)
    server = base.markers(wire, base.WIRE | {"controlStart", "control200", "controlEnd"})
    keys = [k for k, _ in events]
    for i, row in enumerate(reads, 1):
        require(
            keys.count(f"request{i}") == 1
            and keys.count(f"status200_{i}") == int(row.get("status") == 200)
            and keys.count(f"requestfailed{i}") == int("failed" in row)
            and keys.count(f"requestfinished{i}") == int("failed" not in row and "status" in row),
            "Control terminal mismatch",
        )
    steps = ["sent", "firstRequest", "control", "cancelPassed", "secondCall", "bindingAborted"]
    require([k for k in keys if k in steps] == steps, "Different navigation sequence")
    origin = dict(events)["sent"]
    require(
        [k for k, _ in server].count("sent204") == 1 and dict(server)["sent204"] > dict(events)["secondCall"],
        "Unexpected 204",
    )
    require(any(r.get("status") == 200 and "failed" not in r for r in rows), "Missing fresh control")
    result.update(
        page=[[k, t - origin] for k, t in events if t >= origin],
        service=[[k, t - origin] for k, t in server],
        pageDigest=digest(page),
        wireDigest=digest(wire),
    )
    return result


def report(root, run):
    base.nav.source(root / "matrix")
    pins = read_pins(base.nav.PINS)
    files = replay_evidence.render(pins, root / "matrix", [root / "navigation", run / "A"])
    runs = json.loads(files["runs.json"])
    original = read(base.ARCHIVE / "supplement/runs.json")["attempts"]["navigation"]
    exact(runs["attempts"]["navigation"], original, "Different original run")
    fresh = runs["attempts"]["A"]
    require(fresh["tools"][Path(control.__file__).name] == digest(Path(control.__file__)), "Changed driver")
    source = read(base.ARCHIVE / "matrix.json")
    for key in replay_evidence.PROOF:
        require(source["groups"]["A"][key] == runs["groups"]["A"][key], "Mixed build")
    rows = list(map(json.loads, files["paired.jsonl"].splitlines()))
    current = [r for r in rows if r["attempt"] == fresh["attempt"]]
    require(
        [r["case"] for r in current] == ["clients", *control.JOBS["A"]] and current[0]["state"] == "passed",
        "Wrong selection",
    )
    [prior] = [
        r
        for r in rows
        if r["attempt"] == original["attempt"]
        and r["group"] == "A"
        and r["case"] == "nav-cut"
        and r["view"] == "touch"
    ]
    archive = list(map(json.loads, (base.ARCHIVE / "supplement/paired.jsonl").read_text().splitlines()))
    require(prior in archive, "Missing original input")
    results = []
    for r, folder in [(prior, root / "navigation"), *((r, run / "A") for r in current[1:])]:
        require(
            (r["group"], r["engine"], r["view"], r["state"]) == ("A", "firefox", "touch", "failed"),
            "Unexpected result",
        )
        name = r["case"]
        trace = folder / "private" / f"A-{name}-firefox-touch.trace"
        require(digest(trace) == r["trace"], "Changed trace")
        if name == "cut-repeat":
            # This diagnostic label is outside replay_evidence's nav-* family.
            require(digest(trace.with_suffix(".out")) == r["raw"], "Changed repeated report")
            r = dict(r, refresh=base.replay_refresh.counters(read(trace.with_suffix(".out"))))
        results.append(
            dict(base.detail(folder, r, False), **review(trace, r is not prior), attempt=r["attempt"])
        )
    return dict(
        batch=source["batch"],
        group="A",
        run=source["groups"]["A"]["run"],
        observer=digest(Path(control.__file__)),
        cases=results,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("run", type=Path)
    args = cli.parse_args()
    print(json.dumps(report(args.root.resolve(), args.run.resolve()), indent=2))
    raise SystemExit(1)
