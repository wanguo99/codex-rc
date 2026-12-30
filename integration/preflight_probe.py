"""Replay the shared receipt fixture on a frozen Web in fresh loopback-only namespaces."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
from browser_shutdown import stage
from evidence import context, checked_group
from increment_build_compare import DEFAULT as BINARIES, public
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
from web_lab import run_browser

ORIGINAL = "c7f0c6467a8d7840a8f326a979396f692605a3a6"
AMEND = "651a23698ff5356ba8f9ab1f56049bfb4c1bb657"
NEW = "22caed21818dabe485eef6dd1f0e448f5f05bad8"
SCRIPT = "scripts/probe-browser-receipts.py"
BROWSER = "rust-frontend/tests/browser-receipts.mjs"
CASE = "BrowserProbe.test_peer_finishes_turn_after_preflight_before_dispatch"
TOOLS = {
    "browser_shutdown.py": "fd5fdcdf9389700d6ca63605a2d3acb701f0db0279c2f6b5effb7975bda810ae",
    "web_lab.py": "91d6c06280442dbf0e9a5dee1adaa2f03663eb402dacc13f26547cb2214646f9",
}
SOURCES = [
    SCRIPT,
    "scripts/build/web-tests.sh",
    "tests/catalog_fixture.py",
    BROWSER,
    "rust-frontend/tests/fixture-browser.mjs",
    "rust-frontend/tests/session-inspection.mjs",
    "rust-frontend/package-lock.json",
]
ORIGINAL_RUNS = ("suite", "single", "single-again")


def fixed_014(root, group):
    require(group == "D", "014 requires the original D engineering directory")
    original, _, pins = public("014")
    require(
        pins[FE] == ORIGINAL
        and digest(BINARIES) == "3c9d714aff41d60548df7130084ca247d216216c30b897cc44041d767380e18b",
        "Different 014 inputs",
    )
    record = read(BINARIES)["runs"]["014"]["engineering"]
    version = context(root, pins)
    target, proof = checked_group(root, version, group)
    require(
        version[0]["batch"] == record["batch"]
        and version[2]["snapshot"] == record["snapshot"]
        and all(record[k] == proof[k] for k in record.keys() & proof.keys()),
        "Use the first engineering build",
    )
    return original, pins, target, proof


def expected(pins):
    return {
        p: sha256(
            git(ROOT, "show", pins[FE if p.startswith("rust-frontend") else "main"] + ":" + p)
        ).hexdigest()
        for p in SOURCES
    }


def fixtures(root, records):
    for name, h in records.items():
        p = root / name
        require(p.resolve() == p and p.is_file() and digest(p) == h, "Fixture changed: " + name)


def verify_assets(src, proof):
    web = manifest(src / "rust-frontend/dist")
    require(
        web["sha256"] == proof["frontendSha256"] and len(web["files"]) == proof["frontendFiles"],
        "Different Web",
    )


def run(args):
    source, browsers, out = [p.absolute() for p in (args.source, args.browsers, args.out)]
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and all(p == p.resolve() for p in (source, browsers, out))
        and browsers.is_dir()
        and out.parent.stat().st_mode & 0o077 == 0
        and not any(out.is_relative_to(folder) for folder in [source, browsers, ROOT, Path(sys.prefix)]),
        "Use the unprivileged lab venv and a new private directory outside the inputs",
    )
    fixtures(ROOT / "integration", TOOLS)
    if args.batch == "014":
        matrix, pins, target, proof = fixed_014(source, args.group)
    else:
        from preflight_probe_controls import fixed_015

        matrix, pins, target, proof = fixed_015(source, args.group)
    original = expected(pins)
    fixtures(source, original)
    out.mkdir(mode=0o700)
    if args.mode == "original":
        trials = ORIGINAL_RUNS
    else:
        from preflight_probe_controls import cases, prepare

        trials = cases(args.mode)
    command = [
        "/usr/bin/env",
        "RC_TEST_FRONTEND=rust-frontend",
        "WEB_VARIANT=rust-frontend",
        "BACKEND_VARIANT=" + ("rust-backend" if args.group == "D" else "backend"),
        "RC_TIMELINE_HEAP=1",
        "PYTHONPATH=backend:tests",
        sys.executable,
        "-B",
        "-W",
        "error",
        SCRIPT,
    ]
    failed = False
    with TemporaryDirectory(dir=out) as temp:
        src = stage(Path(temp), target, source, pins)
        verify_assets(src, proof)
        fixtures(src, original)
        runtime = dict(
            python=".".join(str(i) for i in sys.version_info[:3]),
            node=subprocess.check_output(["/usr/bin/node", "--version"], text=True, env={}).strip(),
            playwright=read(src / "rust-frontend/node_modules/playwright/package.json")["version"],
            **{k: version(k) for k in ("uvicorn", "websockets")},
        )
        for name in trials:
            trial = out / name
            trial.mkdir(mode=0o700)
            active = original if args.mode == "original" else prepare(src, name, pins)
            fixtures(src, active)
            cmd = command + ([] if name == "suite" else [CASE])
            start = datetime.now(timezone.utc).isoformat()
            result = run_browser(src, browsers, trial, "chromium", "probe", cmd)
            finish = datetime.now(timezone.utc).isoformat()
            verify_assets(src, proof)
            fixtures(src, active)
            record = dict(
                mode=args.mode,
                name=name,
                number=args.batch,
                group=args.group,
                batch=matrix["batch"],
                run=proof["run"],
                web=proof["frontendSha256"],
                source=pins[FE],
                runtime=runtime,
                drivers=TOOLS,
                fixtures=active,
                start=start,
                finish=finish,
                exit=result.returncode,
                log=digest(trial / "probe.log"),
            )
            with (trial / "record.json").open("x") as fp:
                json.dump(record, fp, sort_keys=True)
            print(name, result.returncode, flush=True)
            failed |= result.returncode != 0
    return int(failed)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", choices=["014", "015"])
    p.add_argument("group", choices=["B", "D"])
    p.add_argument("mode", choices=["original", "controls"])
    for k in ("source", "browsers", "out"):
        p.add_argument(k, type=Path)
    return run(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
