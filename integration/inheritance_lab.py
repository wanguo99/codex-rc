"""Verify paired HTTPS migration and restart using the approved 001 offline importer."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.common import digest, require
from service_lab import REVIEWED


STAGES = ("source", "imported", "restart", "rollback", "reopened")
CHECKS = {
    "login",
    "history",
    "receipts",
    "preferences",
    "reading",
    "order",
    "bookmark",
    "replace",
    "notifications",
    "shutdown",
    "post",
}
OFFLINE = {"setup": 0, "source": 1, "import": 1, "rollback": 3, "finish": 5}
SOURCE = dict(
    central_operations=3,
    central_preferences=1,
    central_push_key=1,
    central_push_subscriptions=1,
    web_sessions=3,
    target_grants=1,
    reading=1,
    thread_plans=1,
)


def expected(group):
    phases = []
    for stage, code, rev, new, seen, changed in (
        ("source", "A", 0, 2, 0, 1),
        ("imported", group, 2, 3, 1, 2),
        ("restart", group, 3, 3, 2, 2),
        ("rollback", "A", 2, 3, 1, 2),
        ("reopened", "A", 3, 3, 2, 2),
    ):
        writes = int(rev != new)
        phases.append(
            dict(
                phase=stage,
                group=code,
                prior=rev > 0,
                orderBefore=rev,
                orderAfter=new,
                readingBefore=seen,
                readingAfter=changed,
                resume=writes,
                goalReads=writes,
                devices=2,
                confirmedSteps=3,
                confirmedReceipts=int(rev > 0),
                unknownReceipts=2 if rev else 0,
                manualReconnect=stage == "imported",
            )
        )
    return dict(
        group=group,
        passed=True,
        phases=phases,
        source=SOURCE.copy(),
        rollback=SOURCE.copy(),
        imported=dict(SOURCE, web_sessions=0, central_push_subscriptions=0),
    )


def parse(group, code, data):
    require(group in ("C", "D") and type(code) is int and code in (0, 1), "Invalid trial")
    lines = [s[8:] for s in data.splitlines() if s.startswith(b"INHERIT ")]
    require(len(lines) == 1, "Missing service proof")
    report = json.loads(lines[0])
    require(type(report) is dict and json.dumps(report).encode() == lines[0], "Irregular service proof")
    canonical = expected(group)
    if code:
        phases = report.get("phases")
        require(type(phases) is list, "Missing service stages")
        n = len(phases)
        stage, step, line = (report.get(k) for k in ("stage", "step", "line"))
        require(type(step) is str and type(stage) is str, "Unknown failure location")
        require(n <= len(STAGES) and type(line) is int and 0 <= line < 1000, "Unknown failed attempt")
        if stage == "offline":
            require(OFFLINE.get(step) == n, "Unknown migration step")
        else:
            require(n < len(STAGES) and stage == STAGES[n] and step in CHECKS, "Unknown service step")
        canonical = dict(
            group=group, passed=False, phases=canonical["phases"][:n], stage=stage, step=step, line=line
        )
    require(
        json.dumps(report, sort_keys=True) == json.dumps(canonical, sort_keys=True), "Unexpected trial data"
    )
    return canonical


def run(args):
    os.umask(0o077)
    require(
        os.geteuid() and __debug__ and sys.platform == "linux" and sys.prefix != sys.base_prefix,
        "Use a private unprivileged venv",
    )
    groups = args.groups
    require(len(groups) == len(set(groups)), "Repeated group")
    matrix, root = args.matrix.resolve(strict=True), args.output.absolute()
    require(
        root.resolve() == root and not any(root.is_relative_to(k) for k in (ROOT, matrix, sys.prefix)),
        "Use new private scratch",
    )
    pins = read_pins(args.pins)
    require(
        pins[BE] == REVIEWED
        and pins["main"] == "315a1e8b986f4692015035fe19a591ed0c86f46a"
        and pins[FE] == "05ab68e4d84c279560b83102500e9aedc8f54a3a",
        "Review new fixtures first",
    )
    src = context(matrix, pins)
    root.mkdir(mode=0o700)
    programs, proofs = {}, {}
    for name in ["A", *groups]:
        folder, proof = checked_group(matrix, src, name)
        programs[name] = folder / "backend/codex-rc"
        proofs[name] = {key: proof[key] for key in ("run", "binarySha256")}
    lab = root / "lab"
    extract(ROOT, pins["main"], lab, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], lab, ("scripts",))
    extract(ROOT, pins[FE], lab / "fe", ("scripts",))
    scripts = {}
    for script in ("inheritance_probe.py", "rollback_probe.py"):
        shutil.copyfile(Path(__file__).with_name(script), lab / script)
        scripts[script] = digest(lab / script)
    prefix = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for directory in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        prefix += ["--ro-bind", directory, directory]
    prefix += [
        "--ro-bind",
        lab,
        "/lab",
        "--tmpfs",
        "/etc/ssh",
        "--tmpfs",
        "/tmp",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
    ]
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        LANG="C.UTF-8",
        TMPDIR="/r",
        CODEX_RC_UPDATE_CHECKS="0",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts:/lab/fe/scripts:/lab/fe/scripts/frontend_acceptance",
    )
    results = []
    for name in groups:
        with TemporaryDirectory(dir=root) as scratch:
            (Path(scratch) / "home").mkdir(mode=0o700)
            command = [
                *prefix,
                "--ro-bind",
                programs["A"],
                "/rc/A",
                "--ro-bind",
                programs[name],
                "/rc/" + name,
                "--bind",
                scratch,
                "/r",
                "--chdir",
                "/lab",
                "--",
                sys.executable,
                "-B",
                "inheritance_probe.py",
                name,
            ]
            process = subprocess.run(
                command, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=200
            )
        log = root / (name + ".private")
        log.write_bytes(process.stderr + process.stdout)
        row = parse(name, process.returncode, process.stdout)
        results.append(dict(row, log=digest(log), exit=process.returncode))
        print(
            name, "pass" if row["passed"] else "failed", len(row["phases"]), row.get("step", ""), flush=True
        )
    for group, program in programs.items():
        require(digest(program) == proofs[group]["binarySha256"], "Binary changed")
    report = dict(batch=src[0]["batch"], programs=proofs, scripts=scripts, results=results)
    with (root / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(not all(row["passed"] for row in results))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("pins", "matrix", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--groups", choices=["C", "D"], nargs="+", default=["C", "D"])
    sys.exit(run(p.parse_args()))
