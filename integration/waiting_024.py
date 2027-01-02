"""A/B 024. First checklist, held receipts and out-of-order controls in the original test fixtures."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from batch import FE, ROOT, git, read_pins, require
from ab024_quota import PINS, LOCK
from evidence import checked_group, context
from paired import CASES, summarize
from prepare_matrix import extract
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
from web_lab import run_browser

CONTROLS = {"mode-wait": "plan_wait_pair", "mode-switch": "plan_switch_pair"}
MUST = {
    "mode-wait": {"W19-777", "W19-358.ended"},
    "mode-switch": {"W19-341.other", "W19-533", "W19-341.resubscribe"},
    "timeout": {
        "W19-349.report",
        "W19-778.repeat",
        "W19-350.cancel",
        "W19-357.invalid",
        "W19-350.replacement",
        "W19-358.timeout",
    },
    "stages": {"W19-105.current", "W19-114.previous", "FE11.plan.reportId", "FE11.plan.emptyKeepsConfirmed"},
}
NODE = {
    "main": (
        "tests/workspace/plan-mode.mjs",
        "^Plan: (update request |checklist receipt |regenerate keeps |a timeout rechecks |verified control after a late )",
        24,
    ),
    "modes": (
        "tests/tasks/modes.test.mjs",
        "^W19-(356/358/772/777|358/777|355/357|357/358|356/358 |330/356|105/108|105/106|355/671)",
        9,
    ),
    "receipts": ("tests/fe13/plan-receipts.test.mjs", "^FE13[.]5 ", 9),
    "regenerate": ("tests/fe13/plan-checklist.test.mjs", "regenerate cancel", 1),
}


def command(case, view):
    if case in NODE:
        name, pattern, _ = NODE[case]
        return ["node", "--test-reporter=tap", "--test-name-pattern=" + pattern, name]
    name, *flags = (CONTROLS | CASES)[case].split()
    if view == "touch":
        flags.append("--narrow")
    return [sys.executable, "-B", "-W", "error", f"scripts/frontend_acceptance/{name}.py", *flags]


def browser_source(src):
    return subprocess.check_output(
        [sys.executable, "-B", "-c", "from initial_wait_pair import browser; print(browser(),end='')"],
        cwd=src,
        env={"PYTHONPATH": "backend:tests:scripts:scripts/frontend_acceptance", "PATH": "/usr/bin:/bin"},
    )


def prepare(src, target, pins, group, modules):
    tree = (
        git(ROOT, "rev-parse", pins["main"] + ":frontend" if group == "A" else pins[FE] + ":rust-frontend")
        .decode()
        .strip()
    )
    extract(ROOT, pins["main"], src, ("backend",))
    extract(ROOT, pins[FE], src, ("scripts", "tests"))
    web = src / "frontend"
    extract(ROOT, tree, web)
    shutil.copytree(target / "frontend/dist", web / "dist")
    require(
        digest(web / "package-lock.json") == digest(modules / "package-lock.json"), "Dependency lock mismatch"
    )
    shutil.copytree(
        modules / "node_modules",
        web / "node_modules",
        symlinks=True,
        ignore=shutil.ignore_patterns(".vite", ".vite-temp"),
    )
    # Vite component tests use a disposable cache inside the private namespace.
    (web / ".vite").symlink_to("/r")
    path = src / "scripts/frontend_acceptance/initial_wait_pair.py"
    require(not path.exists() and not path.with_suffix(".mjs").exists(), "Fixture name collision")
    shutil.copyfile(Path(__file__).with_name(path.name), path)
    path.with_suffix(".mjs").write_bytes(browser_source(src))


def run(args):
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix and digest(PINS) == LOCK,
        "Use private non-root Python and 024 pins",
    )
    pins = read_pins(PINS)
    frozen = context(args.matrix, pins)
    public = read(ROOT / "docs/acceptance/024/matrix.json")
    require(public["batch"] == frozen[0]["batch"] == "607cbdfa3bd34190974181cecfcc5796", "Wrong batch")
    if not args.read:
        require(
            args.deps
            and args.output.is_relative_to(ROOT / ".local")
            and not args.output.is_relative_to(args.matrix),
            "Use private scratch and dependencies",
        )
        args.output.mkdir(mode=0o700)
    assets = {}
    for i, group in enumerate("AB"):
        target, proof = checked_group(args.matrix, frozen, group)
        require(proof == public["groups"][group], "Different candidate")
        src = args.output / group / "src"
        if not args.read:
            prepare(src, target, pins, group, args.deps[i])
        path = src / "scripts/frontend_acceptance/initial_wait_pair.py"
        require(
            path.read_bytes() == Path(__file__).with_name(path.name).read_bytes(), "Changed Python fixture"
        )
        require(
            path.with_suffix(".mjs").read_bytes() == browser_source(src),
            "Changed Web fixture",
        )
        dist = src / "frontend/dist"
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web files")
        assets[group] = tls_files(dist), sum(f.is_file() for f in dist.rglob("*"))

    def exercise(job):
        group, case, view = job
        out = args.output / group
        src = out / "src"
        if case in NODE:
            src = src / "frontend"
        label = ".".join(job)
        result = out / (label + ".json")
        log = out / (label + ".log")
        cmd = command(case, view)
        if not args.read:
            code = run_browser(
                src, Path.home() / ".cache/ms-playwright", out, "chromium", label, cmd
            ).returncode
            result.write_text(json.dumps(dict(code=code, cmd=cmd, sha256=digest(log))) + "\n")
        row = read(result)
        require(row["cmd"][1:] == cmd[1:] and digest(log) == row["sha256"], "Wrong command or log")
        text = log.read_text()
        if case in NODE:
            n = NODE[case][2]
            tests = re.findall("^ok [0-9]+ - (.+)$", text, re.M)
            ok = (
                row["code"] == 0
                and len(tests) == len(set(tests)) == n
                and all(re.search(NODE[case][1], title) for title in tests)
                and f"\n1..{n}\n" in text
                and "\n# skipped 0\n" in text
            )
        else:
            (report,) = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
            files, count = assets[group]
            require(all(report[k] == v for k, v in files.items()), "Wrong resource list")
            summary = summarize(report, row["code"], "chromium", group, case, count, view)
            ok = summary["passed"] and MUST.get(case, set()).issubset(summary["checks"])
        print(label, row["code"], "pass" if ok else "review", flush=True)
        return ok

    jobs = [(g, "initial-wait", view) for view in ("desktop", "touch") for g in "AB"]
    jobs.extend((g, "timeout", "desktop") for g in "AB")
    jobs.extend(("A" if k == "main" else "B", k, "fixture") for k in NODE)
    jobs.extend((g, "stages", "desktop") for g in "AB")
    if args.scope:
        jobs = [(g, case, "desktop") for case in CONTROLS for g in "AB"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(exercise, jobs))
    return int(not all(results))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--deps", type=Path, nargs=2, metavar=("A", "B"))
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--scope", action="store_true", help="Mode switch and receipt-first controls")
    opt = cli.parse_args()
    opt.matrix = opt.matrix.resolve(strict=True)
    opt.output = opt.output.resolve()
    raise SystemExit(run(opt))
