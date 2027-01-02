"""Exercise a small, synthetic update response queue against the fixed 001 A/B pages."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, git, read_pins, require
from scripts.build.artifacts import manifest
from scripts.build.common import digest

BATCH = "82df2e9cf94b42e9a5402b0995879a91"
FIXTURES = (
    "fixture-browser",
    "fixture-deployment",
    "session-filter",
    "session-inspection",
    "workspace/fixture-assets",
    "workspace/fixture",
    "workspace/login",
)
# Initial read, explicit check / save / install, and subsequent reads in order.
BASE_CASES = {
    "reader": "",
    "offers": "RCR",
    "checks": "RCCRRCRR",
    "policy": "RSSRS",
    "failed": "RIRRR",
    "restricted": "RIRR",
    "replace": "RI" + "R" * 8,
    "unknown": "RIRRR",
    "update": "RIR",
    "restart": "RIR",
}
BOUNDARIES = {
    "blocked-save": "R",
    "blocked-actions": "R",
    "late-check": "RCR",
    "late-install": "RIR",
    "late-save": "RS",
    "late-read": "RIRR",
}
CALLS = BASE_CASES | BOUNDARIES


def parse(group, case, code, output):
    require(group in ("A", "B") and case in CALLS, "Unknown case")
    lines = [line[6:] for line in output.splitlines() if line.startswith(b"PROBE ")]
    if not lines and code:
        return dict(name=case, passed=False, runnerError=True)
    require(len(lines) == 1, "Missing unique case proof")
    record = json.loads(lines[0])
    require(set(record) == {"name", "calls", "oldSuccess", "line"} and record["name"] == case, "Wrong case")
    require(re.fullmatch("[RCIS]{0,32}", record["calls"]), "Unexpected call labels")
    status, line = record["oldSuccess"], record["line"]
    require(status is None or (case == "policy" and type(status) is bool), "Unexpected text flag")
    require(line is None or (type(line) is int and 0 <= line < 1000), "Unexpected failure")
    expected = (group == "A") if case == "policy" else None
    return {
        **record,
        "passed": code == 0 and line is None and status is expected and record["calls"] == CALLS[case],
    }


def run_case(case, group, web, browsers, app, scratch):
    prefix = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc"):
        prefix.extend(["--ro-bind", p, p])
    for source, target in (
        (app, "/app"),
        (web / "dist", "/app/dist"),
        (web / "node_modules", "/app/node_modules"),
        (browsers, "/browsers"),
    ):
        require(source == source.resolve(strict=True), "Unexpected linked input")
        prefix.extend(["--ro-bind", source, target])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r",
        TMPDIR="/r",
        LANG="C.UTF-8",
        RC_VERSION_FIXTURE="001",
        PLAYWRIGHT_BROWSER="chromium",
        PLAYWRIGHT_BROWSERS_PATH="/browsers",
    )
    with TemporaryDirectory(dir=scratch) as home:
        command = [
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
            home,
            "/r",
            "--chdir",
            "/app",
            "--",
            "node",
            "version_probe.mjs",
            case,
        ]
        try:
            job = subprocess.run(
                command,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=28,
            )
        except subprocess.TimeoutExpired:
            return dict(name=case, passed=False, timeout=True)
    return parse(group, case, job.returncode, job.stdout)


def run(args):
    os.umask(0o077)
    require(os.geteuid() and __debug__ and sys.platform == "linux", "Use an unprivileged Linux account")
    for selection in (args.groups, args.cases):
        require(len(set(selection)) == len(selection) > 0, "Repeated or empty selection")
    browsers = args.browsers.resolve(strict=True)
    history = args.history.resolve(strict=True)
    root = args.output.absolute()
    require(
        root == root.resolve() and not any(root.is_relative_to(k) for k in (ROOT, history, browsers)),
        "Use new private scratch",
    )
    pins = read_pins(ROOT / "integration/batches/001.json")
    matrix = json.loads((ROOT / "docs/acceptance/001/matrix.json").read_bytes())
    require(
        matrix["batch"] == BATCH and all(matrix["branches"][k]["commit"] == v for k, v in pins.items()),
        "Only reviewed batch 001 is supported",
    )
    root.mkdir(mode=0o700)
    app = root / "app"
    (app / "tests/workspace").mkdir(parents=True)
    (app / "node_modules").mkdir()
    (app / "dist").mkdir()
    script = app / "version_probe.mjs"
    script.write_bytes(Path(__file__).with_suffix(".mjs").read_bytes())
    files = {}
    for fixture in FIXTURES:
        path = f"tests/{fixture}.mjs"
        (app / path).write_bytes(git(ROOT, "show", f"{pins['main']}:frontend/{path}"))
        files[path] = digest(app / path)
    report = dict(
        batch=BATCH,
        engine="chromium",
        main=pins["main"],
        probeSha256=digest(script),
        runnerSha256=digest(Path(__file__)),
        fixtures=files,
        groups={},
    )
    passed = True
    for group in args.groups:
        proof = matrix["groups"][group]
        web = history / f"history-{group}-{BATCH}/frontend"
        binding = json.loads((web.parent / ".local/binding.json").read_bytes())
        require(
            all(
                binding[k] == v
                for k, v in dict(
                    batch=BATCH,
                    group=group,
                    run=proof["run"],
                    sha256=proof["frontendSha256"],
                    main=pins["main"],
                ).items()
            ),
            "Wrong history selection",
        )
        require(manifest(web / "dist")["sha256"] == proof["frontendSha256"], "Wrong Web digest")
        package = web / "node_modules/playwright/package.json"
        version = json.loads(package.read_bytes())["version"]
        require(version == "1.65.0", "Review changed Playwright")
        rows = []
        report["groups"][group] = dict(
            run=proof["run"], webSha256=proof["frontendSha256"], playwright=version, cases=rows
        )
        for case in args.cases:
            row = run_case(case, group, web, browsers, app, root)
            rows.append(row)
            with (root / f"{group}-{case}.json").open("x") as stream:
                print(json.dumps(row, sort_keys=True), file=stream)
            print(group, case, row["passed"], row.get("line"), row.get("calls"), flush=True)
            passed &= row["passed"]
        require(manifest(web / "dist")["sha256"] == proof["frontendSha256"], "Web changed")
    with (root / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(not passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("history", "browsers", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--groups", choices=("A", "B"), nargs="+", default=["A", "B"])
    parser.add_argument("--cases", choices=tuple(CALLS), nargs="+", default=list(BASE_CASES))
    sys.exit(run(parser.parse_args()))
