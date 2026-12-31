"""023 B and D. Replay each original touch case with its mandatory two-client pilot."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from types import SimpleNamespace

from batch import ROOT, require
from candidate_controls import bound
import current_order
import replay
import replay_trace
from scripts.build.common import digest
import waits_023 as waits

CONFIG = ROOT / "integration/batches/023.json"
JOBS = {"confirm": "ranks-confirm", "seen": "ranks-seen"}
ORDER = "7dbce3299b1eaec7ee141fb2a749faf868a494de5cc8922f1b240d6382abed5d"
WAITS = "36504b26402fd01281c8149fae9160d7325e687169629acad7286b3b2a7087d1"


def source(matrix):
    require(
        digest(CONFIG) == waits.LOCK
        and json.loads((matrix / "versions.json").read_bytes())["batch"] == waits.BATCH
        and digest(Path(current_order.__file__)) == ORDER
        and digest(Path(waits.__file__)) == WAITS,
        "Review changed inputs",
    )


def prepare(src, cases, group):
    require(group in ("B", "D") and cases in (["clients", j] for j in JOBS.values()), "Wrong touch input")
    for name in waits.SOURCES:
        file = src / waits.script(name)
        require(file.resolve() == file and file.stat().st_nlink == 1, "Expected private fixture copy")
        waits.fixture(file.read_text(), name, "normal")


def replay_case(args):
    require(
        {name for _, name in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Use isolated launcher",
    )
    source(args.matrix)
    args.output /= args.case
    args.cases = ["clients", JOBS[args.case]]
    args.groups, args.views, args.engines = ["B", "D"], ["touch"], ["chromium"]
    args.pins, args.explain = CONFIG, False
    install = bound(replay_trace.install, REGISTRY=waits.registry("normal"))
    trace = SimpleNamespace(**(vars(replay_trace) | dict(install=install)))
    run = bound(replay.run, replay_trace=trace)
    return run(args, prepare_extra=prepare, select_goals=None, cases=None, assess=None)


def launch(matrix, output, browsers):
    os.umask(0o077)
    source(matrix)
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and not output.parent.stat().st_mode & 0o077
        and output.parent.stat().st_uid == os.geteuid(),
        "Private venv and workspace required",
    )
    output.mkdir(mode=0o700)
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, matrix, browsers, sys.prefix):
        cmd.extend(["--ro-bind", path, path])
    cmd.extend(
        [
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--bind",
            output,
            "/r",
            "--chdir",
            ROOT,
            "--",
            sys.executable,
            "-EsB",
            Path(__file__),
            matrix,
            "/r",
            "--browsers",
            browsers,
        ]
    )
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/r", TMPDIR="/r", GIT_OPTIONAL_LOCKS="0")
    results = {}
    for case in JOBS:
        results[case] = subprocess.run([*cmd, "--case", case], stdin=subprocess.DEVNULL, env=env).returncode
        print(case, results[case], flush=True)
        if not (output / case / "run.json").is_file():
            break
    return int(any(results.values()) or results.keys() != JOBS.keys())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=JOBS, help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.browsers = args.browsers.resolve(strict=True)
    if args.case:
        raise SystemExit(replay_case(args))
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers))
