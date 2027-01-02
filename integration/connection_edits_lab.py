"""Compare ordinary profile edits on 006 C/D and the fixed Python reference using the same Web assets."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT
import restore_triggers_lab as triggers
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require

PROBE = "connection_edits_probe.py"
FIXTURE = "c211897b826e72d9ace89880890f1a5b618907917715e8d98adaccadf443ef1f"
POLICY = "32ed7c558dc24a6f8b811952040e601204a64883e0fbfd040d26b7562d239362"
MODES = ("python", "native")
# (phase, logged-in observers, active targets, workbench pongs, minimum wait in milliseconds)
STEPS = (
    ("baseline", 2, 2, 0, 0),
    ("rename", 2, 2, 0, 2250),
    ("forget", 2, 2, 0, 2250),
    ("twoPages", 2, 2, 2, 2250),
    ("ownerLogout", 1, 2, 0, 2250),
    ("manual", 1, 1, 0, 3400),
    ("peerPage", 1, 1, 1, 2250),
    ("restart", 1, 0, 0, 2250),
    ("restartPage", 1, 0, 1, 2250),
    ("newLogin", 2, 0, 0, 2250),
)


def parse(mode, code, raw):
    lines = [line[9:] for line in raw.splitlines() if line.startswith(b"OBSERVED ")]
    require(mode in MODES and len(lines) == 1 and code in (0, 1), "Unknown observation")
    record = json.loads(lines[0])
    rows = record.get("results") if type(record) is dict else None
    require(
        type(rows) is list and len(rows) <= len(STEPS) and (code or len(rows) == len(STEPS)),
        "Incomplete signed-off scenario",
    )
    line = record.get("line")
    require(type(line) is int and (0 < line < 1000 if code else line == 0), "Error location missing")
    checked = []
    for n, row in enumerate(rows):
        name, devices, online, pongs, minimum = STEPS[n]
        require(type(row) is dict, "Unknown step")
        if name == "restart" and row.get("stage") == "requiredLogin":
            name = "requiredLogin"
        delay = row.get("idleMs")
        require(type(delay) is int and minimum <= delay <= 150_000, "Wrong wait")
        checked.append(
            dict(
                stage=name,
                devices=devices,
                online=online,
                pongs=pongs,
                idleMs=delay,
                manual=n >= 5,
                revisions=[2 if n else 1, 1],
                saved=[True, n < 2],
                auth=[1, 1],
                extraDials=0,
                directoryReads=devices * online,
            )
        )
    expected = dict(mode=mode, line=line, passed=code == 0, results=checked)
    require(
        json.dumps(expected, sort_keys=True).encode() == lines[0], "Mixed, invalid, or private observation"
    )
    return expected


def trial(root, group, mode, binary, assets):
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(("--ro-bind", path, path))
    args.extend(
        (
            "--ro-bind",
            root / "lab",
            "/lab",
            "--ro-bind",
            binary,
            "/rc/service",
            "--ro-bind",
            assets,
            "/web/dist",
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
        )
    )
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME="/r/home",
        TMPDIR="/r",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts",
        CODEX_RC_UPDATE_CHECKS="0",
    )
    with TemporaryDirectory(dir=root) as scratch:
        (Path(scratch) / "home").mkdir(mode=0o700)
        args.extend(("--bind", scratch, "/r", "--chdir", "/lab", "--", sys.executable, "-B", PROBE, mode))
        try:
            result = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=150)
        except subprocess.TimeoutExpired as exc:
            result = subprocess.CompletedProcess(args, 124, exc.stdout or b"", exc.stderr or b"")
    log = root / f"{group}-{mode}.private"
    with log.open("xb") as stream:
        stream.write(result.stderr + result.stdout)
    info = dict(group=group, mode=mode, exit=result.returncode, log=digest(log))
    try:
        return info | parse(mode, result.returncode, result.stdout)
    except ValueError:
        return info | dict(incomplete=True, passed=False)


def run(matrix, root):
    require(
        __debug__
        and os.geteuid()
        and sys.platform == "linux"
        and sys.prefix != sys.base_prefix
        and root.resolve() == root
        and not any(root.is_relative_to(k) for k in (ROOT, matrix, sys.prefix)),
        "Use an unprivileged Linux venv with new private scratch",
    )
    require(digest(Path(triggers.__file__)) == POLICY, "Review changed matrix verification")
    programs, report = triggers.prepare("006", matrix, root)
    require(report["probe"] == FIXTURE, "Review changed shared fixture")
    tool = root / "lab" / PROBE
    shutil.copyfile(Path(__file__).with_name(PROBE), tool)
    report.update(
        probe=digest(tool), fixture=FIXTURE, policy=POLICY, limitsMs=dict(idle=2250, manual=3400, pong=6000)
    )
    for group, (binary, assets) in programs.items():
        for mode in MODES:
            row = trial(root, group, mode, binary, assets)
            report["results"].append(row)
            print(group, mode, row["exit"], len(row.get("results", [])), row.get("line"), flush=True)
            if not row["passed"]:
                break
        require(
            digest(binary) == report["programs"][group]["binarySha256"]
            and manifest(assets)["sha256"] == report["programs"][group]["frontendSha256"],
            "Changed output",
        )
        if not row["passed"]:
            break
    with (root / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(not row["passed"])


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.exit(run(args.matrix.absolute(), args.output.absolute()))
