"""Rebuild the two D polling attempts. Export only known counters, stages and hashes."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import BE, FE, require
from message_states import unique
import order_023_seen as original
from order_023_seen_results import read
import polling_delta_023 as driver
from preflight_probe_report import exact
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_results import attempt, summarize

COMMON = dict(gets=1, posts=0, periods=[], notices=0, jobs=0)
NETWORK = dict(
    COMMON, maps=3, pongs=2, closes=[4001, 4001], states=["network", None], eventStreams=[1, 0, 1, 0, 1]
)
RESTART = dict(
    COMMON,
    maps=2,
    pongs=0,
    closes=[1012],
    states=["restart", "restored", None],
    eventStreams=[1, 1],
    observer=dict(notices=0, code=1012),
)
PHASES = {
    "network": ("login", "brief outage", "normal outage and automatic retry"),
    "restart": (
        "login",
        "failed retry preserves planned notice",
        "same origin and database restart",
        "recovery acknowledgment",
    ),
}
RECOVERY_STREAMS = [
    dict(maps=1, notices=0, closed=True, visible=1, pings=[], pongs=0, code=1012),
    dict(maps=0, notices=0, closed=True, visible=0, pings=[], pongs=0),
    dict(maps=1, notices=0, closed=False, visible=1, pings=[], pongs=0),
]
WORKER = "ed11256d6af700fc23adea2a251c05e47fee03371cd8a8c43bf8d6465db1258b"
ARCHIVE = original.PUBLIC.with_name("polling-delta.json")


def events(lines):
    requests = {"network": {}, "restart": {}}
    latest = {"network": 0, "restart": 0}
    for line in lines:
        tag, case, serial, kind, stage = line.split(" ", 4)
        require(
            tag == "RC_ID"
            and case in requests
            and stage in PHASES[case]
            and re.fullmatch("[1-9][0-9]?", serial),
            "Unexpected H027 event",
        )
        position = PHASES[case].index(stage)
        require(position >= latest[case], "H027 stage moved backwards")
        latest[case] = position
        rows = requests[case]
        if kind == "begin":
            require(int(serial) == len(rows) + 1, "Duplicate H027")
            rows[serial] = dict(start=stage)
        else:
            require(
                kind in {"200", "failed"} and serial in rows and "end" not in rows[serial],
                "Unexpected H027 terminal",
            )
            rows[serial].update(end=stage, result=kind)
    require(all("end" in r for items in requests.values() for r in items.values()), "Missing H027 terminal")
    return requests


def transcript(lines, mode):
    require(mode in {"baseline", "cut"}, "Unknown polling mode")
    other = list(lines)

    def section(case):
        # Two login reads and two reconnects. Never move an event across a worker verdict.
        raw = []
        while other and other[0].startswith("RC_ID "):
            raw.append(other.pop(0))
        require(len(raw) == 8 and all(s.startswith(f"RC_ID {case} ") for s in raw), "Wrong H027 section")
        rows = events(raw)[case]
        login, third, fourth, *tail = PHASES[case]
        status = "200" if case == "network" else "failed"
        expected = {
            "1": dict(start=login, end=login, result="200"),
            "2": dict(start=login, end=login, result="200"),
            "3": dict(start=third, end=third, result=status),
            "4": dict(start=fourth, end=tail[0] if tail else fourth, result=status),
        }
        exact(rows, expected, "Changed H027 dispatch or completion phase")
        return rows

    def passed(case, expected):
        prefix = f"PASS Rust {case} F24-021 "
        require(other and other[0].startswith(prefix), "Missing pass")
        obj = json.loads(other.pop(0)[len(prefix) :], object_pairs_hook=unique)
        exact(obj, expected, "Unexpected restart or write")
        return obj

    parsed = {"network": section("network")} if mode == "cut" else {}
    result = dict(network=passed("network", NETWORK))
    if mode == "baseline":
        result.update(restart=passed("restart", RESTART))
        require(not other, "Changed baseline")
        return result
    parsed["restart"] = section("restart")
    require(len(other) == 3, "Expected a failed recovery")
    failed = sum(r["result"] == "failed" for r in parsed["restart"].values())
    recovery = f"Recovery state Rust restart {failed} "
    require(other[0].startswith(recovery), "Cumulative counter changed")
    display = json.loads(other[0][len(recovery) :], object_pairs_hook=unique)
    exact(
        display,
        dict(covered=False, notice="restart", visibility="visible", offline=False),
        "Unexpected presentation",
    )
    prefix = 'FAIL Rust restart recovery acknowledgment TimeoutError 479 GETs 1 POSTs 0 states ["restart"] streams '
    require(
        other[1].startswith(prefix) and other[2] == "FAIL Rust restart Browser regression rust_diff.py 40",
        "Wrong failure site",
    )
    streams = json.loads(other[1][len(prefix) :], object_pairs_hook=unique)
    exact(streams, RECOVERY_STREAMS, "Different WSS closures, recovery or notifications")
    return dict(
        **result,
        requests=parsed,
        display=display,
        streamMaps=[s["maps"] for s in streams],
        failure="restart.recovery-acknowledgment",
    )


def record(folder, mode, pins, ids, target, proof):
    lab = folder / "lab"
    files = {
        driver.WORKER: WORKER,
        driver.BROWSER: sha256(driver.instrument(driver.source(pins), mode).encode()).hexdigest(),
        "rust_regression.py": driver.service.DRIVER,
    }
    exact(read(folder / "polling.json"), dict(mode=mode, files=files), "Changed inputs")
    for name, sha in files.items():
        require(digest(lab / "scripts" / name) == sha, "Unexpected mounted script")
    binary = proof["binarySha256"]
    web = proof["frontendSha256"]
    require(manifest(lab / "frontend/dist")["sha256"] == web, "Wrong staged web")
    suites = driver.SUITES
    plan = dict(
        batch=original.BATCH,
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=original.INVENTORY,
        matrixSource=[pins[BE], pins[FE], digest(target / "backend/build-evidence.json")],
        binary=binary,
        web=web,
        runner=driver.service.DRIVER,
        tool=digest(Path(driver.__file__)),
        suites=suites,
    )
    exact(read(folder / "plan.json"), plan, "Different polling plan")
    log = folder / "result.log"
    captures = folder / "captures"
    rows, samples = attempt(captures, log, binary, ids, suites, original.INVENTORY)
    result = rows["update_polling"]
    require(result["exit"] == int(mode == "cut"), "Wrong suite result")
    baseline = [
        ["H006", "rust", "checked", 200],
        ["H020", "rust", "checked", 200],
        ["H022", "rust", "checked", 200],
        ["H027", "rust", "checked", 200],
        ["H027", "rust", "rejected", 401],
        ["H029", "rust", "checked", 200],
    ]
    exact(samples, {"update_polling": baseline} if mode == "baseline" else {}, "Changed reference samples")
    full = dict(
        plan,
        exit=result["exit"],
        log=digest(log),
        results=summarize(ids, suites, [("initial", rows, samples)]),
    )
    exact(read(folder / "service.json"), full, "Changed service receipt")
    header, *lines = (captures / "update_polling.log").read_text().splitlines()
    require(header == f"Rust dist.sha256={web} binary.sha256={binary}", "Different worker inputs")
    return dict(
        plan,
        delta=driver.delta.DELTA,
        files=files,
        receipt=digest(folder / "service.json"),
        suite=result,
        observed=transcript(lines, mode),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    source = original.candidate(args.matrix.resolve(strict=True))
    data = {mode: record(args.folder / mode, mode, *source) for mode in ("baseline", "cut")}
    if args.output:
        with args.output.open("x") as out:
            print(json.dumps(data, sort_keys=True, indent=2), file=out)
    else:
        exact(read(ARCHIVE), data, "Changed recovery diagnosis")
    print({k: v["suite"]["exit"] for k, v in data.items()})
    raise SystemExit(max(row["suite"]["exit"] for row in data.values()))
