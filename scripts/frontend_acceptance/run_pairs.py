"""Re-run archived FE10 pair cases on a single local build and disposable services.

Examples (from the repository root after building frontend/dist):
  python3 -B scripts/frontend_acceptance/run_pairs.py --id W18-712 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --id W09-250 --with-peer --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --receipts --id W21-159 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --drafts --id W15-106 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --deadlines --id W22-149 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --layout --id W12-278 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --panels --id W24-470 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --short --id W24-596 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --final --id W04-022 --list
  python3 -B scripts/frontend_acceptance/run_pairs.py --id W18-712 --backend python
  python3 -B scripts/frontend_acceptance/run_pairs.py --rust-binary "$RUST_BINARY" --jobs 3
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

from matrix import ROOT, require
from pair_evidence import (
    ARCHIVE,
    BADGE_BUILD,
    DEADLINES,
    DRAFTS,
    ENGINES,
    FINAL,
    FOCUS_BUILD,
    LAYOUT,
    PANELS,
    RECEIPTS,
    SERVICES,
    SHORT,
    Scenario,
    matches,
    read_reports,
    resources,
    summarize,
    variants,
    w_ids,
)


def select(rows, *, entry=None, backend=None, engine=None, interaction=None, with_peer=False):
    """A peer exercises the same input, possibly stopping before the named W."""
    if with_peer:
        require(interaction, "Select a W for comparison")
        rows = list(rows)
        inputs = {
            (case.entry, case.args, case.env, key)
            for case, key, _ in select(rows, entry=entry, engine=engine, interaction=interaction)
        }
    seen = set()
    for row in rows:
        if row["record"] != "pair":
            continue
        case = Scenario.from_record(row)
        require(case.name not in seen, f"Duplicate pair {case.name}")
        seen.add(case.name)
        if (entry and case.entry != entry) or (backend and case.backend != backend):
            continue
        for key, evidence in variants(row).items():
            if engine and key != engine:
                continue
            if with_peer:
                if (case.entry, case.args, case.env, key) not in inputs:
                    continue
            elif interaction and interaction not in w_ids(case, key, evidence):
                continue
            yield case, key, evidence


def command(case, engine, binary):
    # The archive cannot set interpreter paths, arbitrary environment variables
    # or URLs. The terminal fixtures only accept disabled and synthetic modes.
    env = {
        k: v for k, v in os.environ.items() if not re.match(r"^(?:RC_|CODEX_RC_|FE\d*_|PYTHONOPTIMIZE)", k)
    }
    env.update(PYTHONPATH="backend:tests:scripts", PLAYWRIGHT_BROWSER=engine)
    env.update(case.env)
    interpreter = ROOT / ".venv/bin/python"
    args = [str(interpreter) if interpreter.is_file() else sys.executable, "-B", str(case.script), *case.args]
    if case.backend == "rust":
        require(binary is not None and binary.is_file(), "Specify an isolated Rust executable")
        args.extend(["--rust-binary", str(binary)])
    return args, env


def capture(case, engine, folder, binary):
    """Collect a disposable fixture. Each caller must check the actual observations."""
    name = case.name + "-" + engine
    target = folder / (name + ".jsonl")
    log = folder / (name + ".log")
    args, env = command(case, engine, binary)
    with target.open("x") as output, log.open("x") as error:
        proc = subprocess.Popen(args, cwd=ROOT, stdout=output, stderr=error, env=env, start_new_session=True)
        try:
            # One fixture registers five SSH targets. Keep the browser budget
            # unchanged and allow its mandatory fifth registration to wait.
            delay = (
                301
                if case.entry == "refresh_queue_pair" and case.backend == "python" and not case.args
                else 0
            )
            proc.wait(timeout=320 + delay)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            raise
    require(
        proc.returncode == 0
        and not re.search(
            "Traceback|handler failed|AssertionError|unhandled", log.read_text(errors="replace")
        ),
        "Fixture failed",
    )
    return read_reports(target)


def exercise(job, folder, binary, assets):
    case, engine, expected = job
    name = case.name + "-" + engine
    try:
        reports = capture(case, engine, folder, binary)
        current = summarize(case, engine, reports, assets, reports[0]["browserVersion"])
        require(matches(current, expected), "Steps differ from reference")
    except (IndexError, KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError) as exc:
        # Do not print fixture output or exception strings containing browser context.
        return name, type(exc).__name__
    return name, "pass"


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--backend", choices=SERVICES)
    parser.add_argument("--engine", choices=ENGINES)
    parser.add_argument("--entry", help="Fixture name without .py")
    parser.add_argument("--id", help="W identifier, e.g. W18-712")
    versions = parser.add_mutually_exclusive_group()
    parser.set_defaults(archive=ARCHIVE)
    for option, path, description in (
        ("--receipts", RECEIPTS, "Use the follow-up build with isolated receipt queries"),
        ("--drafts", DRAFTS, "Use the follow-up build with scoped draft recovery errors"),
        ("--deadlines", DEADLINES, "Use the follow-up build with the v2 target status deadline"),
        ("--layout", LAYOUT, "Use the layout and keyboard regression build"),
        ("--panels", PANELS, "Use the build with responsive panel focus and deferred management"),
        ("--short", SHORT, "Use the follow-up build for short desktop viewports"),
        ("--final", FINAL, "Use the post-migration build for final regression and refusal checks"),
        ("--focus", FOCUS_BUILD, "Use the final follow-up build with dialog focus recovery"),
        ("--badges", BADGE_BUILD, "Use the follow-up build with verified pending badges"),
    ):
        versions.add_argument(option, dest="archive", action="store_const", const=path, help=description)
    parser.add_argument(
        "--with-peer",
        action="store_true",
        help="Also select the same input on the other service, even if it cannot reach this W",
    )
    parser.add_argument("--list", action="store_true", help="List selected pairs without launching services")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if args.with_peer and not args.id:
        parser.error("--with-peer requires --id")
    jobs = list(
        select(
            read_reports(args.archive),
            entry=args.entry,
            backend=args.backend,
            engine=args.engine,
            interaction=args.id,
            with_peer=args.with_peer,
        )
    )
    if not jobs or args.jobs < 1:
        parser.error("Select at least one pair and one worker")
    if args.list:
        for case, engine, evidence in jobs:
            if args.with_peer and args.id not in w_ids(case, engine, evidence):
                print(case.name, engine, "peer-only")
            else:
                print(case.name, engine)
        return 0
    if not __debug__ or os.geteuid() == 0:
        parser.error("Run with assertions enabled as a non-root user")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    if any(case.backend == "rust" for case, _, _ in jobs) and not (binary and binary.is_file()):
        parser.error("Set --rust-binary or select --backend python")
    assets = resources(ROOT / "frontend/dist")
    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="fe-pairs-", dir=local))
    print(folder.relative_to(ROOT), flush=True)
    failures = 0
    with (folder / "results.jsonl").open("x") as report, ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(exercise, job, folder, binary, assets) for job in jobs]
        for future in as_completed(futures):
            name, status = future.result()
            print(json.dumps(dict(name=name, status=status)), file=report, flush=True)
            if status != "pass":
                failures += 1
                print(name, status, flush=True)
    require(assets == resources(ROOT / "frontend/dist"), "Build changed while running")
    print(len(jobs), "scenarios", failures, "failures", assets["manifestSha256"])
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
