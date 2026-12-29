"""Read-only worker inside a network namespace. No caller-provided script or service paths."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import mkdtemp
import time

COUNT = 2283


def catalog(root):
    from fe13_replay import Task, archives, oracles, read_reports, require, select

    history = {}
    for file in archives(root):
        rows = read_reports(file)
        indexes = {r["id"]: n for n, r in enumerate(rows, 1) if r["record"] == "pair"}
        for case, engine, reports in select(rows, backend="rust"):
            require(
                case.backend == "rust" and (root / case.script).is_file(), "Archived Rust fixture required"
            )
            history.setdefault((case, engine), []).append((f"{file.name}:{indexes[case.name]}", reports))
    jobs = {}
    for (case, engine), groups in history.items():
        item = Task(case, engine, oracles(groups))
        require(item.name not in jobs, "Ambiguous task name")
        jobs[item.name] = item
    require(len(jobs) == COUNT, "Different Rust catalog")
    return dict(sorted(jobs.items()))


def run_one(job, folder, assets, binary):
    from fe13_replay import ERRORS, ROOT, capture, file_hash, inspect

    start = time.monotonic()
    status, reason = "failed", "capture"
    try:
        raw = capture(job.case, job.engine, folder, binary)
        reason = "invalid-report"
        result, _ = inspect(job, raw, assets, ROOT)
        reason = result.get("mismatch")
        if not reason:
            status = "observed"
    except subprocess.TimeoutExpired:
        reason = "worker-timeout"
    except ERRORS:
        pass
    return dict(
        name=job.name,
        status=status,
        reason=reason,
        elapsed=round(time.monotonic() - start, 3),
        rawSha256=file_hash(folder / (job.name + ".jsonl")),
        logSha256=file_hash(folder / (job.name + ".log")),
    )


def main():
    from fe13_replay import ASSETS, ROOT, digest, encode, file_hash, require, resources

    require(
        os.geteuid() != 0
        and __debug__
        and Path.cwd() == ROOT
        and not (ROOT / ".venv").exists()
        and Path(__file__) == Path("/audit.py"),
        "Use the isolated archive driver",
    )
    settings = json.load(sys.stdin)
    cfg = settings["config"]
    binary = Path("/codex-rc")
    local = ROOT / ".local"
    require(
        cfg == json.loads((local / "service.json").read_bytes())
        and cfg["group"] in ("C", "D")
        and file_hash(binary) == cfg["binary"]
        and file_hash(Path(__file__)) == cfg["worker"],
        "Wrong worker or executable",
    )
    tasks = catalog(ROOT)
    names = settings["names"] or list(tasks)
    workers = settings["workers"]
    require(
        1 <= workers <= 4 and len(names) == len(set(names)) and set(names) <= tasks.keys(), "Bad selection"
    )
    info = json.loads((ROOT / "fe13-source.json").read_bytes())
    assets = {k: info[k] for k in ASSETS}
    require(assets == resources(ROOT / "frontend/dist"), "Different Web")
    folder = Path(mkdtemp(prefix=f"rust-replay-{cfg['group']}-", dir=local))
    snapshot = dict(config=cfg, jobs=names, assets=assets, workers=workers)
    (folder / "snapshot.json").write_text(encode(snapshot) + "\n")
    print(folder.name, len(names), flush=True)
    failures = 0
    results = folder / "results.jsonl"
    with results.open("x") as out, ThreadPoolExecutor(max_workers=workers) as pool:
        submitted = [pool.submit(run_one, tasks[name], folder, assets, binary) for name in names]
        for i, future in enumerate(as_completed(submitted), 1):
            row = future.result()
            print(encode(row), file=out, flush=True)
            failures += int(row["status"] != "observed")
            if i % 50 == 0 or i == len(names):
                print("completed", i, "failed", failures, flush=True)
    require(
        file_hash(binary) == cfg["binary"] and assets == resources(ROOT / "frontend/dist"), "Inputs changed"
    )
    code = int(bool(failures))
    with (folder / "finished.json").open("x") as f:
        print(
            encode(dict(exit=code, resultsSha256=file_hash(results), snapshotSha256=digest(snapshot))), file=f
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
