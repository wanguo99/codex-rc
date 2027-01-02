"""Recheck 007 offline schema and publication boundaries. Never start a service."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, require
import offline_checks
from scripts.build.common import digest

CASES = ("check21", "check22", "check23", "missing", "readonly", "interrupted")
HELPER = "offline_checks.py"
HELPER_SHA = "74cda7f8a744fb7638c93d3a81d92328d4de1ddf0056b93b6364b679d90b517f"
PROBE = "migration_review_probe.py"
PROBE_SHA = "3544b1367b370a4c87cba498bb49d39a8e2eb0f49748f158feb83a6a048b527d"


def expected(name):
    require(name in CASES, "Unknown migration review")
    data = dict(case=name, frozenUnchanged=True)
    if name.startswith("check"):
        return dict(
            data,
            sourceSchema=int(name[-2:]),
            refusalExit=1,
            reason="not-installed",
            stdoutBytes=0,
            copyUnchanged=True,
        )
    data.update(
        sourceSchema=24,
        backupSchema=24,
        publishedOnFailure=False,
        restoredSchema=25,
        restoredAuthorization="isolated",
        restoredPersonal=False,
        restoredReceipts=3,
    )
    if name == "missing":
        return dict(data, refusals=dict(directory=1, database=1, manifest=1, envelope=1))
    return dict(
        data,
        failedExit=1 if name == "readonly" else -9,
        privateStagesLeft=0 if name == "readonly" else 1,
        originalFilesUnchanged=True,
        verifiedBackups=2,
        retryAuthorization="isolated",
        retrySchema=25,
        retryPersonal=True,
    )


def encoded(name):
    return (json.dumps(expected(name), sort_keys=True) + "\n").encode()


def trial(output, lab, program, group, name):
    require(group in ("C", "D") and name in CASES, "Only the reviewed 007 offline cases")
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid", "--new-session"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(("--ro-bind", path, path))
    args.extend(
        (
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--ro-bind",
            lab,
            "/lab",
            "--ro-bind",
            program,
            offline_checks.PROGRAM,
        )
    )
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/r", TMPDIR="/r", CODEX_RC_UPDATE_CHECKS="0")
    with TemporaryDirectory(dir=output) as tmp:
        args.extend(
            (
                "--bind",
                tmp,
                "/r",
                "--chdir",
                "/lab",
                "--",
                sys.executable,
                "-EsB",
                "-W",
                "error",
                PROBE,
                name,
            )
        )
        try:
            proc = subprocess.run(
                args,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                env=env,
                timeout=120,
            )
        except subprocess.TimeoutExpired as exc:
            proc = subprocess.CompletedProcess(args, 124, exc.stdout or b"", exc.stderr or b"")
    log = output / f"{group}-{name}.private"
    with log.open("xb") as stream:
        stream.write(proc.stderr + proc.stdout)
    passed = proc.returncode == 0 and not proc.stderr and proc.stdout == encoded(name)
    row = dict(group=group, case=name, exit=proc.returncode, passed=passed, log=digest(log))
    if passed:
        row.update(json.loads(proc.stdout))
    return row


def drivers(folder):
    for name, sha in ((HELPER, HELPER_SHA), (PROBE, PROBE_SHA)):
        path = folder / name
        require(path == path.resolve() and path.is_file() and digest(path) == sha, "Changed review probe")


def run(matrix, output, groups=("C", "D"), cases=CASES):
    require(
        groups
        and cases
        and len(set(groups)) == len(groups)
        and len(set(cases)) == len(cases)
        and set(groups) <= {"C", "D"}
        and set(cases) <= set(CASES),
        "Unexpected review selection",
    )
    tools = ROOT / "integration"
    drivers(tools)
    lab, programs, report = offline_checks.prepare(matrix, output, "007", HELPER)
    with (lab / PROBE).open("xb") as stream:
        stream.write((tools / PROBE).read_bytes())
    report.update(probe=PROBE_SHA, fixtures=offline_checks.FIXTURE_SHA, results=[])
    for group, name in product(groups, cases):
        drivers(lab)
        offline_checks.check_fixtures(lab)
        program = programs[group]
        checksum = report["programs"][group]["binarySha256"]
        require(digest(program) == checksum, "Program changed")
        row = trial(output, lab, program, group, name)
        with (output / "attempts.jsonl").open("a") as stream:
            print(json.dumps(row, sort_keys=True), file=stream)
        report["results"].append(row)
        print(group, name, row["exit"], "pass" if row["passed"] else "failed", flush=True)
        require(digest(program) == checksum, "Program changed")
    with (output / "report.json").open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    return int(not all(row["passed"] for row in report["results"]))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", nargs="+", choices=("C", "D"), default=("C", "D"))
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    args = parser.parse_args()
    sys.exit(run(args.matrix.absolute(), args.output.absolute(), args.groups, args.cases))
