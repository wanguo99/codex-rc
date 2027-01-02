"""Exercise both Rust executables on synthetic legacy personal stores. Keep errors private."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import extract
from rollback_lab import review
from scripts.build.common import digest, require
from service_lab import BASE08, REVIEWED

CASES = ("copy", "missing", "corrupt", "future", "occupied", "readonly", "interrupt")

EXPECTED_ROWS = {
    **dict.fromkeys(
        ("appearance", "session_menus", "plan_preferences", "chat_controls", "reading", "thread_deletions"), 2
    ),
    **dict.fromkeys(("thread_terminals", "thread_plans", "thread_dismissals", "thread_mute_owners"), 1),
}


def safe_record(name, report):
    require(name in CASES and type(report) is dict, "Unknown experiment")
    if name == "copy":
        require(
            set(report) == {"sessions", "revision", "rows"}
            and report["sessions"] == [2, 0]
            and report["revision"] == 6,
            "Unexpected import summary",
        )
        require(
            report["rows"] == EXPECTED_ROWS and all(type(v) is int for v in report["rows"].values()),
            "Missing records",
        )
    elif name == "interrupt":
        require(
            set(report) == {"stagingLeft", "freshDestinationIsolated"}
            and report["freshDestinationIsolated"] is True
            and type(report["stagingLeft"]) is int
            and 0 <= report["stagingLeft"] <= 5,
            "Unexpected interruption report",
        )
    else:
        require(set(report) == {"refused"} and report["refused"] is True, "Expected rejection")
    return report


def run(a):
    os.umask(0o077)
    require(
        os.geteuid() and __debug__ and sys.platform == "linux" and sys.prefix != sys.base_prefix,
        "Use a private unprivileged Linux venv",
    )
    require(len(a.groups) == len(set(a.groups)) and len(a.cases) == len(set(a.cases)), "Duplicate test")
    root = a.output.absolute()
    if a.report.resolve().is_relative_to(ROOT):
        require(
            set(a.groups) == {"C", "D"} and set(a.cases) == set(CASES), "Only full evidence in the repository"
        )
    matrix = a.matrix.resolve(strict=True)
    require(
        root == root.resolve() and not any(root.is_relative_to(p) for p in (matrix, ROOT, sys.prefix)),
        "New private location only",
    )
    pins = read_pins(a.pins)
    require(pins[BE] in (REVIEWED, BASE08), "Review importer before use")
    review(matrix, pins)
    src = context(matrix, pins)
    root.mkdir(mode=0o700)
    lab = root / "lab"
    extract(ROOT, pins["main"], lab, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], lab, ("scripts",))
    shutil.copyfile(Path(__file__).with_name("personal_probe.py"), lab / "personal_probe.py")
    observations = []
    for group in a.groups:
        target, proof = checked_group(matrix, src, group)
        binary = target / "backend/codex-rc"
        require(digest(binary) == proof["binarySha256"], "Wrong service")
        for name in a.cases:
            label = group + "-" + name
            with TemporaryDirectory(dir=root) as tmp:
                cmd = [
                    "bwrap",
                    "--die-with-parent",
                    "--unshare-net",
                    "--unshare-pid",
                    *[
                        arg
                        for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix)
                        for arg in ("--ro-bind", p, p)
                    ],
                    "--ro-bind",
                    lab,
                    "/lab",
                    "--ro-bind",
                    binary,
                    "/rc/service",
                    "--dev",
                    "/dev",
                    "--proc",
                    "/proc",
                    "--tmpfs",
                    "/tmp",
                    "--tmpfs",
                    "/etc/ssh",
                    "--bind",
                    tmp,
                    "/r",
                    "--chdir",
                    "/lab",
                    "--",
                    sys.executable,
                    "-B",
                    "-W",
                    "error",
                    "personal_probe.py",
                    name,
                ]
                proc = subprocess.run(
                    cmd,
                    env=dict(
                        PATH="/usr/bin:/bin",
                        LANG="C.UTF-8",
                        HOME="/r",
                        TMPDIR="/r",
                        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts",
                        CODEX_RC_UPDATE_CHECKS="0",
                    ),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=150,
                )
            log = root / (label + ".private")
            log.write_bytes(proc.stderr + proc.stdout)
            row = dict(
                group=group,
                case=name,
                run=proof["run"],
                binary=proof["binarySha256"],
                exit=proc.returncode,
                passed=proc.returncode == 0,
                log=digest(log),
            )
            if not proc.returncode:
                row.update(safe_record(name, json.loads(proc.stdout)))
            observations.append(row)
            print(label, proc.returncode, flush=True)
    with a.report.open("x") as out:
        print(
            json.dumps(
                dict(batch=src[0]["batch"], source=pins["main"], rust=pins[BE], cases=observations),
                sort_keys=True,
                indent=2,
            ),
            file=out,
        )
    return int(any(not x["passed"] for x in observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("pins", "matrix", "output", "report"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--groups", nargs="+", choices=("C", "D"), default=("C", "D"))
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    sys.exit(run(parser.parse_args()))
