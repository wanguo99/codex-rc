"""Replay focused FE12 cases. Preserve historical diagnostics as separate runs."""

import argparse

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from time import monotonic

from case_assertions import add_cases
from condition_assertions import apply_conditions
from run_browser import ROOT, digest, prepare, require

ENGINES = ("chromium", "firefox", "webkit")
HERE = Path(__file__).parent
JOBS = {
    "click": ("review/review-workspace-click", ""),
    "plan": ("frontend/tests/tasks/stages.test.mjs", "^W19-031"),
    "drag": ("scripts/frontend_acceptance/plan_contracts.mjs", "^W19-0(27|35)"),
    "menu": ("scripts/frontend_acceptance/fe11_catalog_highlight.mjs", ""),
    "revision": ("scripts/frontend_acceptance/fe11_reopen.mjs", "^W07-070/071"),
    "nav": ("navigation", ""),
    "early": ("early-navigation", ""),
    "proof": (
        "proof-early-navigation",
        "^(mobile drawer|layout resize|threshold equality|a collapsed desktop)",
    ),
    "prefs": (
        "preferences",
        "^(mobile history|history denial|temporary and|reduced motion|all five reorder)",
    ),
    "search": ("proof-early-organization", "^(desktop|mobile) history search displays"),
    "order": ("review/review-order-transitions", "^(只读账户|移出落点)"),
    "sort": ("frontend/tests/workspace/drag-lifetime.mjs", "^W09-251"),
}


def configure(engine, lab):
    os.environ["PLAYWRIGHT_BROWSER"] = engine
    frontend = ROOT / "frontend"
    stamp, _ = prepare(lab, frontend)
    apply_conditions(lab / "tests")
    add_cases(lab / "tests")
    observer = lab / "tools/observe.mjs"
    source = observer.read_text().replace("process.env.NODE_V8_COVERAGE", "process.env.RC_ASSERT_DIR")
    target = "file.startsWith(app + '/frontend/tests/')"
    require(source.count(target) == 1, "Review observer")
    observer.write_text(
        source.replace(target, "(" + target + " || file.startsWith(app + '/scripts/frontend_acceptance/'))")
    )
    target_dir = lab / "run/scripts/frontend_acceptance"
    target_dir.mkdir(parents=True)
    for file, _ in JOBS.values():
        if file.startswith("scripts/"):
            shutil.copyfile(ROOT / file, lab / "run" / file)
    output = dict(
        engine=engine, snapshot=stamp, source=digest(frontend / "src"), assets=digest(frontend / "dist")
    )
    return output


def measured(lab):
    return {
        name: digest(lab / name) for name in ("run/frontend", "run/scripts", "tests", "tools", "original")
    }


def replay(engine, lab, groups):
    output = configure(engine, lab)
    baseline = measured(lab)
    observer = lab / "tools/observe.mjs"
    report = lab / "probe.json"
    print(lab, flush=True)
    for group in groups:
        file, pattern = JOBS[group]
        folder = lab / group
        folder.mkdir()
        entry = lab / "run" / file if file.endswith(".mjs") else lab / "tests" / (file + ".test.mjs")
        args = ["node", "--test", "--test-concurrency=1"]
        if pattern:
            args.append("--test-name-pattern=" + pattern)
        env = dict(
            os.environ,
            RC_ASSERT_DIR=str(folder),
            RC_INVENTORY_LAB=str(lab),
            NODE_OPTIONS="--import=" + observer.as_uri(),
        )
        started = monotonic()
        with (folder / "tap").open("w") as stream:
            result = subprocess.run(
                [*args, str(entry)], cwd=lab / "run", env=env, stdout=stream, stderr=subprocess.STDOUT
            )
        for name in ("cases.jsonl", "conditions.jsonl"):
            if (lab / name).is_file():
                (lab / name).rename(folder / name)
        output[group] = dict(
            code=result.returncode, seconds=round(monotonic() - started, 2), hash=digest(folder)
        )
        print(engine, group, output[group], flush=True)
        report.write_text(json.dumps(output, sort_keys=True))
    require(measured(lab) == baseline, "Assembly changed")
    require(not any(output[group]["code"] for group in groups), "Preserve failed samples")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=ENGINES)
    parser.add_argument("--groups", nargs="+", choices=tuple(JOBS))
    args = parser.parse_args()
    root = ROOT / ".local"
    root.mkdir(exist_ok=True)
    replay(
        args.engine,
        Path(tempfile.mkdtemp(prefix="static-" + args.engine + "-", dir=root)),
        args.groups or JOBS,
    )


if __name__ == "__main__":
    main()
