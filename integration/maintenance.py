"""Measure local CLI versions in empty directories and run finite reference queue checks."""

import argparse
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

from batch import BE, ROOT, git, read_pins, require
from evidence import context, checked_group
from prepare_matrix import extract
from scripts.build.common import digest
from web_lab import run_browser

EXPECTED = {
    "test_cache_and_coalesced_bound": "F18-017",
    "test_scopes_are_distinct": "F18-017",
    "test_retry_and_continue": "F18-017",
    "test_newer_record_preempts_retry": "F18-017",
    "test_one_error_and_bounded_backlog": "F22-046",
}


def queue_cases(log, code):
    cases = {}
    for line in log.splitlines():
        match = re.fullmatch(r"(test_\w+) \(__main__\.\w+\.\1\) \.\.\. (ok|FAIL|ERROR)", line)
        if match:
            require(match[1] not in cases, "Repeated case")
            cases[match[1]] = dict(feature=EXPECTED[match[1]], status=match[2])
    require(
        cases.keys() == EXPECTED.keys() and len(re.findall("^Ran 5 tests in .*s$", log, re.M)) == 1,
        "Incomplete queue tests",
    )
    success = all(row["status"] == "ok" for row in cases.values())
    require(code == int(not success) and log.rstrip().endswith("OK") == success, "Wrong test result")
    return cases


def queues(pins, folder):
    source = folder / "reference"
    source.mkdir()
    extract(ROOT, pins["main"], source, ["backend"])
    probe = source / "reference_queues.py"
    shutil.copyfile(Path(__file__).with_name(probe.name), probe)
    empty = folder / "unused"
    empty.mkdir()
    result = run_browser(
        source, empty, folder, "none", "queues", [sys.executable, "-B", "-W", "error", probe.name]
    )
    log = folder / "queues.log"
    return dict(
        cases=queue_cases(log.read_text(), result.returncode),
        log=digest(log),
        probe=digest(probe),
        exit=result.returncode,
    )


def versions(pins):
    fields = ast.parse(git(ROOT, "show", pins["main"] + ":backend/codex_rc/__init__.py")).body
    [python] = [
        ast.literal_eval(f.value)
        for f in fields
        if isinstance(f, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "__version__" for t in f.targets)
    ]
    rust = tomllib.loads(git(ROOT, "show", pins[BE] + ":rust/Cargo.toml").decode())["package"]
    return {"python": python, "rust": rust["name"] + " " + rust["version"]}


def check_cli(key, target, proof, expected, private):
    binary = target / "backend/codex-rc"
    binary_digest = proof["binarySha256"]
    require(digest(binary) == binary_digest, "Different program")
    args = ["version"] if key in "AB" else ["--version"]
    actual = expected["python" if key in "AB" else "rust"]
    # Only one executable is mounted. HOME, CWD and temporary data have distinct empty paths.
    fresh = private / key
    fresh.mkdir()
    opts = ["bwrap", "--unshare-net", "--unshare-pid", "--die-with-parent"]
    for name in ("/bin", "/lib", "/lib64", "/usr", "/etc"):
        opts.extend(["--ro-bind", name, name])
    for part in ("home", "tmp", "work"):
        (fresh / part).mkdir()
        opts.extend(["--bind", fresh / part, "/" + part])
    cmd = [
        *opts,
        "--tmpfs",
        "/etc/ssh",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--ro-bind",
        binary,
        "/app/codex-rc",
        "--chdir",
        "/work",
        "--",
        "/app/codex-rc",
        *args,
    ]
    job = subprocess.run(
        cmd,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=40,
        env={"PATH": "/usr/bin:/bin", "HOME": "/home", "TMPDIR": "/tmp", "LANG": "C.UTF-8"},
    )
    (private / (key + ".out")).write_bytes(job.stdout)
    (private / (key + ".err")).write_bytes(job.stderr)
    require(digest(binary) == binary_digest, "Program changed")
    remaining = {p.name: len(list(p.rglob("*"))) for p in fresh.iterdir()}
    matched = job.stdout == (actual + "\n").encode()
    return dict(
        feature="F24-030",
        run=proof["run"],
        binary=binary_digest,
        arguments=args,
        expected=actual,
        match=matched,
        exit=job.returncode,
        stderrBytes=len(job.stderr),
        remaining=remaining,
        passed=matched and not any(remaining.values()) and not job.stderr and job.returncode == 0,
    )


def run(args):
    os.umask(0o077)
    require(__debug__ and os.geteuid() != 0 and sys.prefix != sys.base_prefix, "Use locked environment")
    private = args.private.absolute()
    root = args.matrix.resolve(strict=True)
    require(
        private == private.resolve()
        and not private.is_relative_to(ROOT)
        and not private.is_relative_to(root),
        "Keep the lab private",
    )
    private.mkdir()
    pins = read_pins(args.pins)
    src = context(root, pins)
    reference = queues(pins, private)
    expected = versions(pins)
    groups = {}
    for key in "ABCD":
        target, proof = checked_group(root, src, key)
        groups[key] = check_cli(key, target, proof, expected, private)
        print(key, groups[key]["passed"], groups[key]["remaining"], groups[key]["exit"])
    print("reference", reference["exit"])
    with args.output.open("x") as f:
        print(
            json.dumps(
                dict(
                    groups=groups, queue=reference, batch=src[0]["batch"], python=pins["main"], rust=pins[BE]
                ),
                indent=2,
                sort_keys=True,
            ),
            file=f,
        )
    return int(bool(reference["exit"]) or any(not r["passed"] for r in groups.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("pins", "matrix", "private", "output"):
        cli.add_argument(arg, type=Path)
    sys.exit(run(cli.parse_args()))
