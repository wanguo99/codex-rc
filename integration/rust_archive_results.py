"""Check Rust fixture receipts and assertion sets, preserving all failures and separate trial runs."""

import argparse
from collections import defaultdict
import json
import math
import os
from pathlib import Path
import re
import sys

from archive_results import ENGINES, FLAGS, JOB, KINDS, STAGE, W, observation, publish
from batch import ROOT, read_pins
from rollup import tls_files
from rust_archive import binding, check
from rust_archive_worker import catalog, COUNT
from scripts.build.common import digest, require


def files(p, expected=None):
    require(p.resolve() == p and p.is_file(), "Missing or linked evidence")
    if expected is not None:
        require(digest(p) == expected, "Changed file")
    return p.read_bytes()


def validate_snapshot(data, cfg, assets, tasks, full):
    names = data["jobs"]
    require(
        set(data) == {"config", "assets", "jobs", "workers"}
        and data["config"] == cfg
        and data["assets"] == assets
        and type(data["workers"]) is int
        and 1 <= data["workers"] <= 4,
        "Different snapshot",
    )
    require(
        names
        and len(set(names)) == len(names)
        and set(names) <= tasks.keys()
        and all(JOB.fullmatch(name) for name in names),
        "Invalid archived selection",
    )
    require(not full or (len(names) == COUNT and names == list(tasks)), "Expected complete ordered first run")
    return names


def verified_labels(anchors):
    tags = defaultdict(set)
    for item in anchors:
        require(item["kind"] in KINDS and set(item.get("flags", [])) <= FLAGS, "Unreviewed label")
        if "w" in item:
            require(W.fullmatch(item["w"]), "Invalid W")
            for kind in (item["kind"], *item.get("flags", [])):
                tags[kind].add(item["w"])
    return {k: sorted(v) for k, v in tags.items()}


def attempt(lab, folder, task, entry, assets, run, line):
    from fe13_replay import inspect, w_ids
    from fe13_replay_audit import anchors, JOBS
    from fe11_replay_review import diagnose

    require(
        set(entry) == JOBS
        and task.name == entry["name"]
        and task.engine in ENGINES
        and task.case.backend == "rust",
        "Wrong task",
    )
    require(
        type(entry["elapsed"]) in (int, float) and math.isfinite(entry["elapsed"]) and entry["elapsed"] >= 0,
        "Bad duration",
    )
    body = files(folder / (task.name + ".jsonl"), entry["rawSha256"])
    log = files(folder / (task.name + ".log"), entry["logSha256"])
    base = dict(
        job=task.name,
        engine=task.engine,
        run=run,
        line=line,
        status=entry["status"],
        reason=entry["reason"],
        rawSha256=entry["rawSha256"],
        logSha256=entry["logSha256"],
    )
    try:
        raw = [json.loads(s) for s in body.splitlines()]
        require(not body or body.endswith(b"\n"), "Partial line")
    except ValueError:
        require(base["status"] == "failed", "Unreadable success")
        raw = []
        base["failure"] = "unreadable-report"
    if base["status"] == "failed":
        result = observation(base)
        expected = sorted(w_ids(task.case, task.engine, task.groups[0][1]))
        require(all(W.fullmatch(w) for w in expected), "Invalid expectation")
        result["affected"] = expected
        if not raw:
            result.setdefault("failure", "no-report")
            return result
        # Some upstream failures provide only a marker. Quarantine before reading any stage.
        if not all(
            isinstance(x, dict)
            and x.get("engine") == task.engine
            and re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", x.get("browserVersion", ""))
            and (
                task.case.entry == "pair_probe"
                or (x.get("backend") == "rust" and all(x.get(k) == v for k, v in assets.items()))
            )
            for x in raw
        ):
            result["failure"] = "unverified-report"
            return result
        info = diagnose(raw, task.groups, task.case, task.engine, assets)
        marker = next((x for x in raw if "failed" in x), {})
        if STAGE.fullmatch(str(marker.get("failed", ""))):
            result["stage"] = marker["failed"]
        if type(marker.get("line")) is int and marker["line"] > 0:
            result["sourceLine"] = marker["line"]
        if entry["reason"] in ("earlier-oracle", "different-oracle"):
            require(info["failure"] == entry["reason"], "Wrong expectation")
        require(re.fullmatch(r"[a-z][a-z0-9-]{0,48}", info["failure"]), "Unknown failure")
        result["failure"] = info["failure"]
        result["version"] = raw[0]["browserVersion"]
        return result
    require(not re.search(rb"Traceback|handler failed|AssertionError|unhandled", log), "Unsuccessful process")
    outcome, checks = inspect(task, raw, assets, lab)
    result = observation({**base, **outcome})
    result["labels"] = verified_labels(anchors(task, checks, raw))
    return result


def read_run(lab, cfg, folder, assets, tasks, serial, full):
    from fe13_replay import digest as record_hash

    require(
        folder == folder.resolve()
        and folder.parent == lab / ".local"
        and folder.name.startswith("rust-replay-" + cfg["group"] + "-"),
        "Wrong lab",
    )
    snap = json.loads(files(folder / "snapshot.json"))
    names = validate_snapshot(snap, cfg, assets, tasks, full)
    done = json.loads(files(folder / "finished.json"))
    raw = files(folder / "results.jsonl", done["resultsSha256"])
    require(done["snapshotSha256"] == record_hash(snap) and raw.endswith(b"\n"), "Incomplete worker")
    rows = [json.loads(s) for s in raw.splitlines()]
    require(len(rows) == len(names) and {row["name"] for row in rows} == set(names), "Interrupted run")
    failed = sum(row["status"] == "failed" for row in rows)
    require(done["exit"] == int(bool(failed)), "Failed runs must remain visible")
    results = [attempt(lab, folder, tasks[r["name"]], r, assets, serial, n) for n, r in enumerate(rows, 1)]
    return dict(
        run=serial,
        received=len(rows),
        failures=failed,
        snapshotSha256=done["snapshotSha256"],
        resultsSha256=done["resultsSha256"],
    ), results


def main(a):
    os.umask(0o077)
    require(__debug__ and os.geteuid() != 0 and sys.prefix != sys.base_prefix, "Use the locked environment")
    paths = [p.absolute() for p in a.runs]
    pilots = [p.absolute() for p in a.pilot]
    require(len(set(paths + pilots)) == len(paths) + len(pilots), "Duplicate evidence")
    require(not a.partial or not a.dest.resolve().is_relative_to(ROOT), "Private trial only")
    require(not a.retry_dir.resolve().is_relative_to(ROOT), "Keep retry input private")
    checkout = a.checkout.resolve(strict=True)
    lab, cfg, target = binding(a.matrix.resolve(strict=True), checkout, read_pins(a.pins), a.group)
    sys.path.insert(0, str(checkout / "scripts/frontend_acceptance"))
    check(lab, cfg, target / "backend/codex-rc")
    assets = tls_files(target / "frontend/dist")
    tasks = catalog(lab)
    records, tests, history = [], [], defaultdict(list)
    for n, p in enumerate(paths, 1):
        run, entries = read_run(lab, cfg, p, assets, tasks, n, n == 1 and not a.partial)
        records.append(run)
        for r in entries:
            attempts = history[r["job"]]
            if n > 1 and not a.partial:
                require(attempts and attempts[-1]["status"] == "failed", "Rerun only a previous failure")
            attempts.append(r)
            tests.append(r)
    trial = []
    for n, p in enumerate(pilots, 1):
        run, entries = read_run(lab, cfg, p, assets, tasks, n, False)
        trial.append(dict(**run, trials=entries))
    pages = cfg["pageInputs"]
    public = {
        **pages,
        "group": a.group,
        "binary": cfg["binary"],
        "worker": cfg["worker"],
        "rust": cfg["rust"],
        "pilots": trial,
    }
    status = dict(requireAll=not a.partial, exit=int(any(r["failures"] for r in records)))
    retry = sorted(k for k, v in history.items() if v[-1]["status"] == "failed")
    a.retry_dir.mkdir(exist_ok=True)
    path = a.retry_dir / ("retry-" + a.group + ".txt")
    with path.open("x") as out:
        for k in retry:
            print(k, file=out)
    publish(a.dest, a.group, public, status, records, tests, history, retry, a.partial)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("pins", "matrix", "checkout", "dest"):
        cli.add_argument(k, type=Path)
    cli.add_argument("group", choices=("C", "D"))
    cli.add_argument("runs", type=Path, nargs="+")
    cli.add_argument("--pilot", type=Path, action="append", default=[])
    cli.add_argument("--retry-dir", type=Path, required=True)
    cli.add_argument("--partial", action="store_true")
    main(cli.parse_args())
