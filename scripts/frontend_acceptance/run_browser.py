"""Run original assertions against a private copy of the current frontend build."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import monotonic

from fixtures import adapt
from matrix import ROOT, HISTORY, matrix, validate, require

HARNESS = "32b6d9a42389c74b516b3e41f36ad1c32b5293bea5eaf7903e2269288abe5bd3"


def digest(folder):
    h = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "node_modules" not in path.parts and ".vite" not in path.parts:
            h.update(path.relative_to(folder).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def log_digests(lab):
    return {
        name: hashlib.sha256((lab / name).read_bytes()).hexdigest()
        for name in ("output.log", "assertions.jsonl", "conditions.jsonl", "cases.jsonl", "observed.txt")
        if (lab / name).is_file()
    }


def integration_suite(lab, env, suite):
    # Use the existing isolated ASGI/SSH fixtures, with a private dist and tests.
    # Only the interpreter and its installed dependencies come from the caller.
    run = lab / "run"
    for name in ("backend", "tests"):
        shutil.copytree(ROOT / name, run / name, ignore=shutil.ignore_patterns("__pycache__"))
    (run / "scripts").mkdir()
    login = suite == "login"
    script = "scripts/" + ("test-shared-login.py" if login else "probe-browser-receipts.py")
    shutil.copyfile(ROOT / script, run / script)
    if not login:
        shutil.copyfile(ROOT / "scripts/fixture_tls.py", run / "scripts/fixture_tls.py")
    env["PYTHONPATH"] = "backend:tests"
    python = ROOT / ".venv/bin/python"
    return [
        str(python) if python.exists() else "python3",
        "-B",
        "-W",
        "error",
        script,
        "--terminal" if login else "-v",
    ]


def prepare(lab, frontend, *, original_reviews=False):
    run = lab / "run"
    require((frontend / "dist/index.html").is_file(), "Build frontend before running tests")
    shutil.copytree(frontend, run / "frontend", ignore=shutil.ignore_patterns(".vite", "node_modules"))
    shutil.copytree(
        frontend / "node_modules",
        run / "frontend/node_modules",
        symlinks=True,
        ignore=shutil.ignore_patterns(".vite"),
    )
    for name in ("api-v2.json", "events-v2.json"):
        dest = lab / "original/docs" / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / "docs" / name, dest)
    source = ROOT / HISTORY
    shutil.copytree(source, lab / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    (lab / "tools").mkdir()
    shutil.copyfile(source.parent / "tools/observe.mjs", lab / "tools/observe.mjs")
    change = Path(__file__).with_name("settings_change.mjs")
    shutil.copyfile(change, lab / "tools" / change.name)
    # The historical runner only permits its 462e8e22 export. Use a distinct
    # snapshot identity for this runner, without touching the archive or tests.
    harness = lab / "tests/harness.mjs"
    require(hashlib.sha256(harness.read_bytes()).hexdigest() == HARNESS, "Review historical harness changes")
    stamp = digest(run / "frontend")
    (lab / "snapshot").write_text(stamp)
    lines = harness.read_text().splitlines(keepends=True)
    require("join(lab, 'base')" in lines[11], "Unexpected historical bootstrap")
    lines[11] = f"assert.equal(readFileSync(join(lab, 'snapshot'), 'utf8'), '{stamp}')\n"
    # Each Node test worker can warm up its own Vite dependencies concurrently.
    # Reusing one cache makes simultaneous directory renames fail with EEXIST.
    code = "".join(lines)
    default_cache = "process.env.RC_INVENTORY_CACHE ?? 'default'"
    require(code.count(default_cache) == 1, "Review Vite worker cache")
    harness.write_text(code.replace(default_cache, "String(process.pid)"))
    return stamp, adapt(
        lab / "tests",
        original_reviews=original_reviews,
        fe13=(frontend.parent / "fe13-source.json").is_file(),
    )


def filter_cases(rows, owner, priority):
    selected = [
        row
        for row in rows
        if (not owner or owner in (row["owner"], row["owner"].split(".")[0]))
        and (not priority or row["priority"])
    ]
    require(selected, "No matching interactions")
    return {
        r.split(":")[0]
        for row in selected
        for r in [*row["checks"], *(x[1] for x in row["baseline"]["references"].values())]
    }


def workspace_entries(files: list[Path], directory: Path, refs: set[str]) -> list[Path]:
    """Assertions in a helper run through the importing test, never by running the helper alone."""
    prefix = "frontend/tests/"
    selected = []
    for path in files:
        folder = path.parent.relative_to(directory).as_posix()
        dependencies = re.findall(r"""(?:\bfrom|\bimport)\s+['"]\./([\w-]+\.mjs)['"]""", path.read_text())
        paths = {prefix + folder + "/" + name for name in [path.name, *dependencies]}
        if paths & refs:
            selected.append(path)
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=[
            "history",
            "workspace",
            "browser",
            "operations",
            "domain",
            "accessibility",
            "session-list",
            "interactions",
            "auth-coordinator",
            "recovery",
            "runtime",
            "http",
            "review",
            "timeline",
            "conversation",
            "tasks",
            "task-review",
            "usage",
            "landscape",
            "auth-baseline",
            "assets",
            "history-window",
            "login",
            "receipts",
            "delta",
        ],
        default="history",
    )
    parser.add_argument(
        "--priority", action="store_true", help="only historical files linked to the priority set"
    )
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument(
        "--conditions", action="store_true", help="run additional result probes on the private copy"
    )
    parser.add_argument("--cases", action="store_true", help="verify individual inputs in historical loops")
    parser.add_argument(
        "--original-reviews",
        action="store_true",
        help="diagnose historical expectations before branch revisions",
    )
    parser.add_argument("--fe13", action="store_true", help="Use the validated FE13 lab case index")
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend")
    parser.add_argument("--match", help="comma separated filename substrings")
    parser.add_argument("--owner", help="filter historical test files by FE2 or FE2.1")
    args = parser.parse_args()
    if args.original_reviews and (args.suite != "history" or args.cases or args.conditions):
        parser.error("--original-reviews requires plain history tests without extra probes")
    if args.jobs < 1:
        parser.error("jobs must be positive")
    if args.suite not in ("history", "workspace") and (args.priority or args.match or args.owner):
        parser.error("file filters apply only to history and workspace")
    if args.fe13:
        from fe13_lab import ledger

        require(args.frontend.resolve() == ROOT / "frontend", "Wrong FE13 projection")
        rows = ledger(ROOT)
    else:
        rows = matrix()
    validate(rows)
    local = ROOT / ".local"
    local.mkdir(mode=0o700, exist_ok=True)
    lab = Path(tempfile.mkdtemp(prefix="fe-" + args.suite + "-", dir=local))
    print(lab.relative_to(ROOT), flush=True)
    stamp, changes = prepare(lab, args.frontend.resolve(), original_reviews=args.original_reviews)
    probes = {}
    if args.conditions:
        from condition_assertions import apply_conditions

        probes = apply_conditions(lab / "tests")
    cases = {}
    if args.cases:
        if args.suite != "history":
            parser.error("--cases applies only to history")
        from case_assertions import add_cases

        cases = add_cases(lab / "tests")
    observer = lab / "tools/observe.mjs"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("RC_INVENTORY_", "CODEX_RC_", "RC_TIMELINE_")) and k != "MENU_SHOT"
    }
    # The observer only needs the output path. Avoid V8 coverage of node_modules.
    env.update(RC_INVENTORY_LAB=str(lab), PLAYWRIGHT_BROWSER=env.get("PLAYWRIGHT_BROWSER", "chromium"))
    observer.write_text(
        observer.read_text().replace("process.env.NODE_V8_COVERAGE", "process.env.RC_ASSERT_DIR")
    )
    async_observer = observer.with_name("observe-async.mjs")
    shutil.copyfile(Path(__file__).with_name(async_observer.name), async_observer)
    env.update(
        RC_ASSERT_DIR=str(lab),
        NODE_OPTIONS=f"--import={observer.as_uri()} --import={async_observer.as_uri()}",
    )
    files = []
    if args.suite == "history" or (
        args.suite == "workspace" and (args.priority or args.match or args.owner or args.jobs > 1)
    ):
        directory, prefix = lab / "tests", HISTORY
        if args.suite == "workspace":
            directory, prefix = lab / "run/frontend/tests", "frontend/tests/"
            # The combined suite has only static imports. Use its registration
            # list, not a glob that would also execute test helper modules.
            source = (directory / "workspace-domains.mjs").read_text()
            names = re.findall(r"^import '\./(workspace/[\w-]+\.mjs)'$", source, re.M)
            require(len(set(names)) == len(names) == source.count("import "), "Review workspace registry")
            files = [directory / name for name in names]
        else:
            files = sorted(directory.rglob("*.test.mjs"))
        if args.priority or args.owner:
            refs = filter_cases(rows, args.owner, args.priority)
            if args.suite == "workspace":
                files = workspace_entries(files, directory, refs)
            else:
                files = [p for p in files if prefix + p.relative_to(directory).as_posix() in refs]
        if args.match:
            files = [p for p in files if any(q in p.name for q in args.match.split(","))]
        require(files, "No matching tests")
        cmd = ["node", "--test", f"--test-concurrency={args.jobs}", *[str(p) for p in files]]
    elif args.suite in ("login", "receipts"):
        cmd = integration_suite(lab, env, args.suite)
    elif args.suite == "history-window":
        env["RC_TIMELINE_FULL_HISTORY"] = "1"
        cmd = ["node", "--test", "frontend/tests/workspace/history-window.mjs"]
    elif args.suite == "delta":
        filename = "frontend/tests/interaction-delta.mjs"
        shutil.copyfile(ROOT / filename, lab / "run" / filename)
        cmd = ["node", "--test", filename]
    else:
        task = "workspace:domains" if args.suite == "workspace" else args.suite
        cmd = ["npm", "--prefix", "frontend", "run", "test:" + task]
    manifest = {
        "suite": args.suite,
        "adaptations": changes,
        "priority": args.priority,
        "owner": args.owner,
        "match": args.match,
        "jobs": args.jobs,
        "snapshot": stamp,
        "frontend": digest(lab / "run/frontend"),
        "probes": probes,
        "cases": cases,
        "tools": digest(lab / "tools"),
        "tests": digest(lab / "tests"),
        "source": digest(lab / "run/frontend/src"),
        "node": subprocess.check_output(["node", "--version"], text=True).strip(),
        "engineOverride": bool(
            env.get("PLAYWRIGHT_BROWSER_EXECUTABLE") or env.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        ),
        "assets": digest(lab / "run/frontend/dist"),
        "engine": env["PLAYWRIGHT_BROWSER"],
        "files": [p.relative_to(directory).as_posix() for p in files],
    }
    if args.original_reviews:
        manifest["originalReviews"] = True
    report = lab / "run.json"
    report.write_text(json.dumps(manifest, indent=2))
    start = monotonic()
    with (lab / "output.log").open("w") as log:
        proc = subprocess.run(cmd, cwd=lab / "run", env=env, stdout=log, stderr=subprocess.STDOUT)
    duration = round(monotonic() - start, 3)
    require(manifest["frontend"] == digest(lab / "run/frontend"), "Source or build changed during tests")
    require(manifest["tests"] == digest(lab / "tests"), "Test snapshot changed during run")
    require(manifest["tools"] == digest(lab / "tools"), "Test helper changed during run")
    hits = {}
    if (lab / "assertions.jsonl").exists():
        for line in (lab / "assertions.jsonl").read_text().splitlines():
            hits.update(json.loads(line))
    manifest.update(
        exitCode=proc.returncode, assertionLines=len(hits), seconds=duration, logs=log_digests(lab)
    )
    report.write_text(json.dumps(manifest, indent=2))
    print(args.suite, len(files), "files", len(hits), "assertion lines", "exit", proc.returncode)
    raise SystemExit(proc.returncode)


if __name__ == "__main__":
    main()
