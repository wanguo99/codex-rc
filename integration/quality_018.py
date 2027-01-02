"""Measure fixed A/B assets and run source-specific restart and terminal probes in private namespaces."""

import argparse
import os
import shutil
from pathlib import Path
import sys
from time import monotonic_ns

from batch import ROOT, read_pins, require
from evidence import context, checked_group
from replay import Journal, interruptible
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from verify_matrix import checked
from web_lab import run_browser, setup_web

PYTHON = [sys.executable, "-B", "-W", "error"]
TASKS = ("quality:budget", "quality:performance", "test:interaction-performance")
MODULES = (
    "test_plan_history",
    "test_commercial_runtime_recovery",
    "test_commercial_writes_recovery",
    "test_ssh_access",
    "test_terminal",
    "test_terminal_mux",
    "test_terminal_status",
)


def command(job, group):
    env = [
        "/usr/bin/env",
        "RC_TIMELINE_HEAP=1",
        "WEB_VARIANT=" + ("frontend" if group == "A" else "rust-frontend"),
        "BACKEND_VARIANT=backend",
    ]
    if job == "test:interaction-performance":
        # Create both targets after run_browser mounts its new /r. The source is read-only.
        return [
            *env,
            "/bin/sh",
            "-ec",
            "mkdir /r/.vite /r/.vite-temp && exec npm --prefix frontend run test:interaction-performance",
        ]
    if job in TASKS:
        return [*env, "npm", "--prefix", "frontend", "run", job]
    if job == "terminal":
        return [*env, "RC_TEST_FRONTEND=frontend", *PYTHON, "scripts/test-shared-login.py", "--terminal"]
    require(job in MODULES, "Unknown Python suite")
    return [*env, *PYTHON, "-m", "unittest", "-v", job]


def run(matrix, output, browsers, jobs):
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not any(output.is_relative_to(p) for p in (matrix, browsers, Path(sys.prefix))),
        "Use private scratch space",
    )
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Require private venv")
    require(jobs and len(set(jobs)) == len(jobs), "Duplicate or empty inputs")
    output.mkdir(mode=0o700)
    keys = [
        (g, j, "python" if j in MODULES else "chromium", "fixture")
        for g in "AB"
        for j in jobs
        if g == "A" or j not in MODULES
    ]
    journal = Journal(output, keys)
    with interruptible():
        try:
            journal.save("running")
            pins = read_pins(ROOT / "integration/batches/018.json")
            src = context(matrix, pins)
            public = checked(ROOT / "docs/acceptance/018/matrix.json")
            journal.data.update(pins=pins, driver=digest(Path(__file__)), batch=public["batch"])
            for g in dict.fromkeys(k[0] for k in keys):
                journal.phase = "prepare-" + g
                journal.save("running")
                target, proof = checked_group(matrix, src, g)
                require(
                    public["batch"] == src[0]["batch"] and public["groups"][g] == proof, "Wrong candidate"
                )
                journal.data["groups"][g] = {k: proof[k] for k in ("frontendSha256", "run")}
                root = output / g
                source, dist = setup_web(root, matrix, pins, target, g)
                if g == "B" and "quality:budget" in jobs:
                    graph = target / "frontend/budget-graph.json"
                    require(
                        not graph.is_symlink()
                        and digest(graph)
                        == "26b9587330b52be994ccad89b87b2b5051a8f34da3a0d43c122d08ce2cb4b2d5",
                        "Wrong build graph",
                    )
                    budget = source / "frontend/.vite"
                    budget.mkdir()
                    shutil.copyfile(graph, budget / graph.name)
                    journal.data["groups"][g]["graph"] = digest(budget / graph.name)
                # Vite's development cache goes on the writable, per-invocation /r mount.
                for name in (".vite", ".vite-temp"):
                    (source / "frontend/node_modules" / name).symlink_to(
                        "/r/" + name, target_is_directory=True
                    )
                journal.phase = "probe"
                journal.save("running")
                for key in keys:
                    if key[0] != g:
                        continue
                    label = key[1].replace(":", "-")
                    journal.emit(key, "started")
                    started = monotonic_ns()
                    proc = run_browser(source, browsers, root, "chromium", label, command(key[1], g))
                    elapsed = (monotonic_ns() - started) // 1000000
                    require(manifest(dist)["sha256"] == proof["frontendSha256"], "Web changed")
                    log = root / (label + ".log")
                    journal.emit(
                        key,
                        "passed" if proc.returncode == 0 else "failed",
                        exit=proc.returncode,
                        elapsedMs=elapsed,
                        log=digest(log),
                    )
        except BaseException as exc:
            journal.data["exception"] = type(exc).__name__
            journal.failed = True
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for k in ("matrix", "output"):
        cli.add_argument(k, type=Path)
    valid = [*TASKS, "terminal", *MODULES]
    cli.add_argument("--jobs", nargs="+", choices=valid, default=valid)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    raise SystemExit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            args.browsers.resolve(strict=True),
            args.jobs,
        )
    )
