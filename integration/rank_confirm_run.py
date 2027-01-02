"""Run one new 010 B touch confirmation with its ordinary clients pilot in isolation."""

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys

from batch import ROOT, git, require
from candidate_controls import bound
from candidate_series import joint_sources
import joint
import paired
from rank_confirm_probe import CASE, SNAPSHOT, observed

DRIVERS = ("paired.py", "current_order.py", "joint.py", "candidate_series.py", "rollup.py")


def verify_drivers():
    for name in DRIVERS:
        file = "integration/" + name
        require(
            (ROOT / file).read_bytes() == git(ROOT, "show", SNAPSHOT + ":" + file), "Review changed " + file
        )


def observed_run():
    require({name for _, name in socket.if_nameindex()} == {"lo"}, "Use the isolated launcher")
    os.umask(0o077)
    matrix, dest, browsers = map(Path, sys.argv[1:])
    verify_drivers()
    pins, _, _ = joint_sources("010", matrix)
    args = argparse.Namespace(matrix=matrix, private=dest, browsers=browsers, group="B", publish=None)
    execute = bound(joint.execute, run=bound(paired.run, probe=observed))
    return execute(args, joint.selection([CASE]), pins)


def run(a):
    matrix, dest, browsers = (p.absolute() for p in (a.matrix, a.dest, a.browsers))
    require(
        os.geteuid() != 0
        and __debug__
        and sys.prefix != sys.base_prefix
        and all(p == p.resolve() for p in (matrix, dest, browsers))
        and matrix.is_dir()
        and browsers.is_dir()
        and not dest.exists()
        and not any(dest.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and not dest.parent.stat().st_mode & 0o077
        and dest.parent.stat().st_uid == os.geteuid(),
        "Use the unprivileged venv and a new output below an owned private folder",
    )
    verify_drivers()
    dest.mkdir(mode=0o700)
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for folder in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, matrix, browsers, sys.prefix):
        command.extend(["--ro-bind", folder, folder])
    # Keep private synthetic UNIX socket names below the platform path limit.
    work = "/r"
    command += [
        "--tmpfs",
        "/etc/ssh",
        "--tmpfs",
        "/tmp",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--bind",
        dest,
        work,
        "--chdir",
        ROOT,
        "--",
        sys.executable,
        "-EsB",
    ]
    if a.mode == "original":
        command += [
            "integration/joint.py",
            matrix,
            work,
            CASE,
            "--number",
            "010",
            "--group",
            "B",
            "--browsers",
            browsers,
        ]
    else:
        command += [
            "-c",
            "import sys;sys.path.insert(0,'integration');from rank_confirm_run import observed_run;sys.exit(observed_run())",
            matrix,
            work,
            browsers,
        ]
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        env=dict(
            PATH="/usr/bin:/bin",
            LANG="C.UTF-8",
            HOME=work,
            TMPDIR=work,
            PYTHONDONTWRITEBYTECODE="1",
            GIT_OPTIONAL_LOCKS="0",
        ),
    ).returncode


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("original", "observe"))
    for name in ("matrix", "dest", "browsers"):
        p.add_argument(name, type=Path)
    sys.exit(run(p.parse_args()))
