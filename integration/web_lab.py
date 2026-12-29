"""Replay original browser suites and the incremental pending-card tests in a fresh network namespace."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, read_pins
from evidence import checked_group, context
from paired import ENGINES
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import require

JOBS = {
    "runtime-events": [
        sys.executable,
        "-B",
        "-W",
        "error",
        "-m",
        "unittest",
        "-v",
        "test_commercial_runtime_events",
    ],
    "session-list": ["npm", "--prefix", "frontend", "run", "test:session-list"],
    "catalog-current": [
        "node",
        "--test",
        "--test-concurrency=1",
        "frontend/tests/fe13/catalog-revocation.test.mjs",
        "frontend/tests/fe13/catalog-startup.test.mjs",
    ],
    "operations": ["npm", "--prefix", "frontend", "run", "test:operations"],
    "browser": ["npm", "--prefix", "frontend", "run", "test:browser"],
    "workspace": ["npm", "--prefix", "frontend", "run", "test:workspace:domains"],
    "receipts": [sys.executable, "-B", "-W", "error", "scripts/probe-browser-receipts.py", "-v"],
    "terminal": [sys.executable, "-B", "-W", "error", "-m", "unittest", "-v", "test_terminal_mux"],
    "events": [sys.executable, "-B", "-W", "error", "scripts/probe-event-delivery.py"],
    "attachments": [
        "node",
        "--test",
        "--test-name-pattern=mobile attachment removal stays",
        "frontend/tests/workspace/interaction-delivery.mjs",
    ],
    "preview": [
        "node",
        "--test",
        "--test-concurrency=1",
        "frontend/tests/workspace/delivery-boundaries.mjs",
    ],
    "stream": [
        "node",
        "--test",
        "--test-concurrency=1",
        "frontend/tests/fe13/interaction-stream.test.mjs",
        "frontend/tests/fe13/interaction-stream-sibling.test.mjs",
        "frontend/tests/interaction-state.mjs",
    ],
    "pending": [
        "node",
        "--test",
        "--test-concurrency=1",
        "frontend/tests/fe13/interaction-count.test.mjs",
        "frontend/tests/fe13/interaction-stale.test.mjs",
        "frontend/tests/interaction-poll.mjs",
    ],
}

SHARED = {"browser", "workspace", "operations", "attachments", "session-list"}
CURRENT = {"pending", "stream", "preview", "catalog-current"}
TAP = {"operations", "attachments", "session-list", "workspace", *CURRENT}
PYTHON = {"runtime-events", "receipts", "terminal"}


def run(a):
    os.umask(0o077)
    require(os.geteuid() and __debug__, "Use unprivileged account with assertions")
    matrix = a.matrix.absolute()
    output = a.output.absolute()
    require(
        output == output.resolve() and not output.is_relative_to(ROOT) and not output.is_relative_to(matrix),
        "Use a new private folder outside the repository",
    )
    require(len(set(a.jobs)) == len(a.jobs) and len(set(a.engines)) == len(a.engines), "Duplicate input")
    require(
        all(k in SHARED or (k in CURRENT) == (a.group == "B") for k in a.jobs),
        "Unsupported Web and test suite",
    )
    pins = read_pins(a.pins)
    src = context(matrix, pins)
    target, proof = checked_group(matrix, src, a.group)
    browsers = a.browsers.resolve(strict=True)
    output.mkdir(mode=0o700)
    source = output / "src"
    extract(ROOT, pins["main"], source, ("backend", "scripts", "tests", "docs"))
    if a.group == "B":
        extract(ROOT, pins[FE] + ":rust-frontend", source / "frontend")
    else:
        extract(ROOT, pins["main"], source, ("frontend",))
    dist = source / "frontend/dist"
    shutil.copytree(target / "frontend/dist", dist)
    cache = output / "npm"
    shutil.copytree(matrix / ".local/builder/downloads/npm/_cacache", cache / "_cacache")
    with TemporaryDirectory(dir=output) as tmp:
        subprocess.run(
            ["npm", "ci", "--prefix", "frontend", "--offline", "--no-audit", "--no-fund", "--cache", cache],
            cwd=source,
            env=dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=tmp, TMPDIR=tmp),
            check=True,
            stdout=subprocess.DEVNULL,
        )
    prefix = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", source, browsers, Path(sys.executable).parents[1]):
        prefix.extend(["--ro-bind", path, path])
    failures = 0
    with (output / "results.jsonl").open("x") as results:
        for engine in a.engines:
            for name in a.jobs:
                require(manifest(dist)["sha256"] == proof["frontendSha256"], "Web changed")
                label = f"{name}-{engine}"
                env = dict(
                    PATH="/usr/bin:/bin",
                    LANG="C.UTF-8",
                    HOME="/r",
                    TMPDIR="/r",
                    PLAYWRIGHT_BROWSERS_PATH=str(browsers),
                    PLAYWRIGHT_BROWSER=engine,
                    PYTHONDONTWRITEBYTECODE="1",
                    PYTHONPATH="backend:tests:scripts",
                )
                with TemporaryDirectory(dir=output) as tmp, (output / (label + ".log")).open("xb") as log:
                    r = subprocess.run(
                        [
                            *prefix,
                            "--tmpfs",
                            "/etc/ssh",
                            "--tmpfs",
                            "/tmp",
                            "--proc",
                            "/proc",
                            "--dev",
                            "/dev",
                            "--bind",
                            tmp,
                            "/r",
                            "--chdir",
                            source,
                            "--",
                            *JOBS[name],
                        ],
                        env=env,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL,
                    )
                row = dict(
                    group=a.group,
                    batch=src[0]["batch"],
                    run=proof["run"],
                    engine=engine,
                    suite=name,
                    exit=r.returncode,
                )
                print(json.dumps(row, separators=(",", ":")), file=results, flush=True)
                print(label, r.returncode, flush=True)
                failures += r.returncode != 0
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("A", "B"))
    parser.add_argument("--jobs", choices=list(JOBS), nargs="+", required=True)
    parser.add_argument("--engines", choices=ENGINES, nargs="+", required=True)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    sys.exit(run(parser.parse_args()))
