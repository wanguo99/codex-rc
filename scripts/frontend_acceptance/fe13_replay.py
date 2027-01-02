"""Replay frozen FE10 Python inputs in a verified FE13 A or B lab.

List exact names first with --list. --case is the scenario including -python,
--job is the full name including the engine. Repeat selectors for alternatives,
combine selector types to intersect. --shard I/N is 1-based within the selected
set. No binary, target, environment override or arbitrary entry is accepted.
See fe13_replay_audit.py to audit batches and compare ordered reruns.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
import time

from fe11_comparison import encode
from fe11_replay_review import observations, oracles
from fe13_lab import verify
from matrix import ROOT, require
from pair_evidence import (
    ASSETS,
    ENGINES,
    PAIRED_STAGES,
    Scenario,
    matches,
    read_reports,
    resources,
    summarize,
    w_ids,
)
from run_pairs import capture, select

ARCHIVES = "dd8d7f3a35e7f9439423d45e9c4114802ceafca71cbdfd256c10a7998802e210"
SCHEMA = "fe13-replay-1"
ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    OverflowError,
    OSError,
    subprocess.SubprocessError,
)


def sha(data):
    return sha256(data).hexdigest()


def digest(value):
    return sha(encode(value).encode())


def file_hash(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked file")
    return sha(path.read_bytes())


@dataclass
class Task:
    case: Scenario
    engine: str
    groups: list

    @property
    def name(self):
        return f"{self.case.name}-{self.engine}"

    def labels(self):
        return {k for _, reports in self.groups for k in w_ids(self.case, self.engine, reports)}


def archives(root):
    files = [root / "docs/progress" / p.name for paths in PAIRED_STAGES.values() for p in reversed(paths)]
    require(digest([(p.name, file_hash(p)) for p in files]) == ARCHIVES, "Different FE10 archives")
    return files


def catalog(root):
    """Scenario includes the entry, Python backend, argument tuple and environment tuple."""
    history = {}
    for file in archives(root):
        rows = read_reports(file)
        positions = {row["id"]: i for i, row in enumerate(rows, 1) if row["record"] == "pair"}
        for case, engine, reports in select(rows, backend="python"):
            require((root / case.script).is_file(), "Missing archived Python entry")
            origin = f"{file.name}:{positions[case.name]}"
            history.setdefault((case, engine), []).append((origin, reports))
    tasks = {}
    for (case, engine), sources in history.items():
        task = Task(case, engine, oracles(sources))
        require(task.name not in tasks, "Ambiguous replay name")
        tasks[task.name] = task
    require(len(tasks) == 2556, "Incomplete Python archive")
    return dict(sorted(tasks.items()))


def choose(tasks, args):
    names = list(args.job)
    for path in args.jobs_file:
        picked = [line.strip() for line in path.read_text().splitlines() if line.strip()]
        require(picked, "Empty job file")
        names.extend(picked)
    selected = list(tasks.values())
    for values, match in (
        (names, lambda task, name: task.name == name),
        (args.case, lambda task, name: task.case.name == name),
        (args.prefix, lambda task, prefix: task.name.startswith(prefix)),
        (args.entry, lambda task, entry: task.case.entry == entry),
        (args.engine, lambda task, engine: task.engine == engine),
        (args.id, lambda task, key: key in task.labels()),
    ):
        if values:
            requested = set(values)
            found = set()
            subset = []
            for task in selected:
                hits = {value for value in requested if value and match(task, value)}
                if hits:
                    found.update(hits)
                    subset.append(task)
            require(found == requested, "Unknown or incompatible selector")
            selected = subset
    if args.shard:
        require(not args.start and args.limit is None, "Use shard or start/limit")
        require(re.fullmatch("[1-9][0-9]*/[1-9][0-9]*", args.shard), "Expected I/N")
        i, n = map(int, args.shard.split("/"))
        size = len(selected)
        require(i <= n <= size, "Invalid shard")
        selected = selected[(i - 1) * size // n : i * size // n]
    else:
        require(args.start >= 0 and (args.limit is None or args.limit > 0), "Invalid range")
        selected = selected[args.start :][: args.limit]
    require(selected, "No jobs")
    return [task.name for task in selected]


def inspect(task, raw, assets, root):
    """A different or earlier oracle never substitutes for the most recent one."""
    require(raw, "No observation")
    version = raw[0]["browserVersion"]
    require(re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,4}", version), "Bad engine version")
    current = summarize(task.case, task.engine, raw, assets, version)
    matched = [index for index, (_, expected) in enumerate(task.groups) if matches(current, expected)]
    result = dict(version=version, matched=matched)
    if matched != [0]:
        return dict(result, mismatch="earlier-oracle" if matched else "different-oracle"), []
    require(
        w_ids(task.case, task.engine, current) == w_ids(task.case, task.engine, task.groups[0][1]),
        "Changed W labels",
    )
    checks = list(observations(root, current))
    require(checks or task.case.entry == "pair_probe", "No assertions")
    return result, checks


def perform(task, folder, assets):
    start = time.monotonic()
    status, reason = "failed", "capture"
    try:
        raw = capture(task.case, task.engine, folder, None)
        reason = "invalid-report"
        result, _ = inspect(task, raw, assets, ROOT)
        reason = result.get("mismatch")
        if not reason:
            status = "observed"
    except subprocess.TimeoutExpired:
        reason = "worker-timeout"
    except ERRORS:
        # Never copy error strings or incomplete results to the summary.
        pass
    return dict(
        name=task.name,
        status=status,
        reason=reason,
        elapsed=round(time.monotonic() - start, 3),
        rawSha256=file_hash(folder / (task.name + ".jsonl")),
        logSha256=file_hash(folder / (task.name + ".log")),
    )


def snapshot(info, names):
    return dict(schema=SCHEMA, source=info, archives=ARCHIVES, jobs=names, runner=file_hash(Path(__file__)))


def worker():
    """Loaded with the isolated lab's own run_pairs, matrix and pair_evidence."""
    require(__debug__ and os.geteuid() != 0 and ROOT == Path.cwd(), "Invalid worker")
    require(not (ROOT / ".venv").exists(), "Unexpected interpreter in lab")
    config = json.load(sys.stdin)
    folder, workers = Path(config["folder"]), config["workers"]
    info = json.loads((ROOT / "fe13-source.json").read_bytes())
    require(info["group"] in ("A", "B") and 1 <= workers <= 6, "Bad execution settings")
    require(
        folder.parent == ROOT / ".local"
        and folder.resolve() == folder
        and folder.name.startswith(f"fe13-replay-{info['group']}-"),
        "Wrong result location",
    )
    snap = json.loads((folder / "snapshot.json").read_bytes())
    names = snap["jobs"]
    require(snap == snapshot(info, names) and names and len(set(names)) == len(names), "Wrong run snapshot")
    assets = {k: info[k] for k in ASSETS}
    require(assets == resources(ROOT / "frontend/dist"), "Wrong build")
    tasks = catalog(ROOT)
    jobs = [tasks[name] for name in names]
    failed = 0
    with (folder / "results.jsonl").open("x") as output, ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(perform, task, folder, assets) for task in jobs]
        for i, future in enumerate(as_completed(futures), 1):
            row = future.result()
            print(encode(row), file=output, flush=True)
            if row["status"] != "observed":
                failed += 1
                print(row["name"], row["reason"], flush=True)
            if i % 50 == 0 or i == len(names):
                print("completed", i, "failed", failed, flush=True)
    require(assets == resources(ROOT / "frontend/dist"), "Build changed during run")
    return int(bool(failed))


def run(lab, info, names, workers):
    require(__debug__ and os.geteuid() != 0 and 1 <= workers <= 6, "Invalid worker count or privileges")
    local = lab / ".local"
    require(local.is_dir() and not local.is_symlink(), "Invalid local directory")
    folder = Path(mkdtemp(prefix=f"fe13-replay-{info['group']}-", dir=local))
    snap = snapshot(info, names)
    (folder / "snapshot.json").write_text(encode(snap) + "\n")
    print(folder.relative_to(lab), len(names), info["manifestSha256"], flush=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if not re.match(r"^(?:RC_|CODEX_RC_|FE[0-9]*_|PYTHONOPTIMIZE|GIT_)", k)
    }
    env.update(
        PYTHONPATH="backend:tests:scripts:scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
        PATH=str(Path(sys.executable).parent) + os.pathsep + env["PATH"],
    )
    # Running from the lab makes capture() use exactly its checked-out scripts
    # and backend. The external runner itself never becomes a lab source file.
    bootstrap = "import runpy,sys; raise SystemExit(runpy.run_path(sys.argv[1])['worker']())"
    try:
        # A short, private parent keeps AF_UNIX fixture paths within Linux limits.
        with TemporaryDirectory(prefix="r", dir=env.get("TMPDIR", ROOT / ".local")) as tmp:
            proc = subprocess.run(
                [sys.executable, "-B", "-c", bootstrap, str(Path(__file__).resolve())],
                cwd=lab,
                env=env | {"TMPDIR": str(Path(tmp).resolve())},
                input=encode(dict(folder=str(folder), workers=workers)),
                text=True,
            )
    finally:
        require(verify(lab) == info, "Lab changed during run")
    results = folder / "results.jsonl"
    rows = read_reports(results)
    require(
        proc.returncode in (0, 1) and len(rows) == len(names) and {r["name"] for r in rows} == set(names),
        "Incomplete worker",
    )
    require(proc.returncode == int(any(r["status"] != "observed" for r in rows)), "Inconsistent exit code")
    finish = dict(exit=proc.returncode, resultsSha256=file_hash(results), snapshotSha256=digest(snap))
    with (folder / "finished.json").open("x") as output:
        print(encode(finish), file=output)
    return proc.returncode


def parser():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--list", action="store_true", help="Print exact selected names without executing")
    p.add_argument("--lab", type=Path)
    p.add_argument("--commit", help="Full checkout SHA, mandatory for execution")
    p.add_argument("--jobs", type=int, default=1, help="1 to 6 isolated workers")
    for flag in ("prefix", "entry", "case", "job", "id"):
        p.add_argument("--" + flag, action="append", default=[])
    p.add_argument("--engine", action="append", choices=ENGINES, default=[])
    p.add_argument("--jobs-file", type=Path, action="append", default=[], help="One exact job per line")
    p.add_argument("--shard", metavar="I/N")
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--limit", type=int)
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    try:
        if args.list and not args.lab:
            require(not args.commit, "Select a lab to check the commit")
            lab = ROOT
        else:
            require(args.lab and args.commit, "Specify lab and commit")
            lab = args.lab.resolve()
            require(lab.is_relative_to(ROOT / ".local") and lab != ROOT / ".local", "Expected a private lab")
            info = verify(lab)
            require(info["checkout"] == args.commit and info["group"] in ("A", "B"), "Wrong candidate")
        tasks = catalog(lab)
        try:
            names = choose(tasks, args)
        except ValueError:
            print("Check selectors, range, shard and nonempty job files. Nothing executed.", file=sys.stderr)
            return 2
        if args.list:
            print("\n".join(names))
            return 0
        return run(lab, info, names, args.jobs)
    except ERRORS as error:
        # Only own static validation messages can be printed.
        print("Invalid replay inputs or incomplete worker.", type(error).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
