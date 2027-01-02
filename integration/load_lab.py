"""Compare verified Web builds with a single set of frontend load and responsive fixtures."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from batch import ROOT, read_pins
from evidence import checked_group, context
from paired import ENGINES, prepare
from scripts.build.common import require
from scripts.build.artifacts import manifest

# Run the same pinned harness for both dist trees. The browser has only loopback and synthetic responses.
JOBS = {
    "startup": "local-performance-budget",
    "timeline": "timeline-performance",
    "catalog": "catalog-pressure",
    "breakpoints": "workspace-breakpoints",
    "landscape": "workspace-landscape",
    "rail": "workspace-rail-return",
    "panel": "workspace-panel-focus",
    "motion": "workspace-delivery-motion",
    "accessible": "workspace-accessibility",
}


def test(root, engine, job, group, a, folder, builds, browsers):
    label = f"{group}-{job}-{engine}"
    program = root / "tests" / (JOBS[job] + ".mjs")
    require(program.is_file(), "Missing fixture")
    environment = dict(
        PATH="/usr/bin:/bin",
        HOME="/r",
        TMPDIR="/r",
        LANG="C.UTF-8",
        PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        PLAYWRIGHT_BROWSER=engine,
    )
    args = []
    if job == "catalog":
        require(group == "AB" and engine == "chromium", "CDP needed")
        environment["RC_CATALOG_SAMPLES"] = str(a.samples)
        args.append("/reference")
    elif job == "timeline":
        environment["RC_TIMELINE_SENDS"] = "100"
        environment["RC_TIMELINE_HEAP"] = str(int(engine == "chromium"))
    current = "B" if group == "AB" else group
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/etc", "/lib", "/lib64", browsers):
        cmd.extend(["--ro-bind", p, p])
    cmd.extend(
        [
            "--ro-bind",
            root,
            "/lab",
            "--ro-bind",
            builds[current],
            "/lab/dist",
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
        ]
    )
    if group == "AB":
        cmd.extend(["--ro-bind", builds["A"], "/reference"])
    log = folder / (label + ".log")
    start = monotonic()
    with TemporaryDirectory(dir=folder) as tmp, log.open("xb") as stream:
        result = subprocess.run(
            [*cmd, "--bind", tmp, "/r", "--chdir", "/lab", "--", "node", "tests/" + program.name, *args],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
        )
    row = dict(
        group=group,
        engine=engine,
        job=job,
        seconds=round(monotonic() - start, 3),
        exit=result.returncode,
        fixture=sha256(program.read_bytes()).hexdigest(),
        log=sha256(log.read_bytes()).hexdigest(),
    )
    print(label, result.returncode, row["seconds"], flush=True)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--groups", choices=list("AB"), nargs="+", default=["A", "B"])
    p.add_argument("--jobs", choices=list(JOBS), nargs="+", required=True)
    p.add_argument("--engines", choices=ENGINES, nargs="+", default=["chromium"])
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--samples", type=int, choices=range(1, 8), default=3)
    a = p.parse_args()
    os.umask(0o077)
    require(os.geteuid() and __debug__, "Use unprivileged lab")
    for values in (a.engines, a.groups, a.jobs):
        require(len(values) == len(set(values)), "Duplicate selection")
    require(
        "catalog" not in a.jobs or (a.engines == ["chromium"] and a.groups == ["A", "B"]),
        "Catalog is a paired Chromium test",
    )
    root = a.matrix.absolute()
    out = a.output.absolute()
    require(
        out == out.resolve() and not out.is_relative_to(ROOT) and not out.is_relative_to(root),
        "Private scratch only",
    )
    src = context(root, read_pins(a.pins))
    programs = {g: checked_group(root, src, g) for g in "AB"}
    builds = {g: dest / "frontend/dist" for g, (dest, _) in programs.items()}
    proof = {g: record["frontendSha256"] for g, (_, record) in programs.items()}
    browsers = a.browsers.resolve(strict=True)
    out.mkdir(mode=0o700)
    harness, _ = prepare(out, programs["B"][0], src[0], "B", root, browsers)
    failed = False
    with (out / "results.jsonl").open("x") as report:
        for engine in a.engines:
            for name in a.jobs:
                for g in ["AB"] if name == "catalog" else a.groups:
                    for role, dist in builds.items():
                        require(manifest(dist)["sha256"] == proof[role], "Different Web")
                    row = test(harness / "frontend", engine, name, g, a, out, builds, browsers)
                    row.update(batch=src[0]["batch"], frontendSha256=proof)
                    if name == "catalog":
                        row["samples"] = a.samples
                    print(json.dumps(row, sort_keys=True), file=report, flush=True)
                    failed |= row["exit"] != 0
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
