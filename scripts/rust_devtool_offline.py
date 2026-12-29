#!/usr/bin/python3 -IB
"""Run unmodified Devtool A/C tasks with private temporary paths on an offline host.

The short-lived Docker adapter replaces only the framework's exact /tmp tmpfs
option. Some SSH fixtures require an absolute path, regardless of TMPDIR.
The framework retains control of image selection, container lifetime and exits.
"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PROFILES = {"A": "config-origin-backend-origin-frontend", "C": "config-rust-backend-origin-frontend"}
TOOL = "65a778f01c9627ab369b6325611b504f725024040dba5c978ac83b027a89b4c4"


def checked_root(path):
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError("Choose a real, absolute scratch directory")
    if path.is_relative_to("/tmp") or "," in str(path) or ":" in str(path):
        raise ValueError("Unsafe scratch path")
    return path


def adapt_create(argv, root):
    # Never interpret the container command or its arguments as Docker options.
    stop = next((i for i, arg in enumerate(argv) if re.fullmatch(r"sha256:[0-9a-f]{64}", arg)), None)
    if stop is None or argv[0] != "create":
        raise ValueError("Expected a pinned task image")
    flags = argv[:stop]
    if "--read-only" not in flags or "--pull=never" not in flags:
        raise ValueError("Expected a read-only, offline build")
    network = [i for i, arg in enumerate(flags) if arg.split("=")[0] in ("--network", "--net")]
    if len(network) != 1 or flags[network[0] : network[0] + 2] != ["--network", "none"]:
        raise ValueError("Only disconnected jobs can use the fixed path")
    at = flags.index("--tmpfs")
    if flags.count("--tmpfs") != 1 or flags[at : at + 2] != [
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,mode=1777",
    ]:
        raise ValueError("Unexpected temporary mount layout")
    fixed = tempfile.mkdtemp(dir=checked_root(root), prefix="job-")
    return argv[:at] + ["--mount", f"type=bind,src={fixed},dst=/tmp"] + argv[at + 2 :]


def docker():
    path = Path(__file__).resolve()
    args = sys.argv[1:]
    if args[:1] == ["create"]:
        args = adapt_create(args, path.parent)
    os.execv(os.environ["RC_OFFLINE_DOCKER"], ["docker", *args])


def run(task, profile, jobs, parent):
    root = Path(__file__).resolve().parents[1]
    tool = root / "devtool"
    if tool.is_symlink() or not tool.is_file() or hashlib.sha256(tool.read_bytes()).hexdigest() != TOOL:
        raise ValueError("Check the pinned Devtool binary")
    client = shutil.which("docker")
    if not client or os.geteuid() == 0:
        raise ValueError("Use an ordinary account with Docker access")
    with tempfile.TemporaryDirectory(dir=checked_root(parent), prefix="rc-") as private:
        shim = Path(private) / "docker"
        shutil.copyfile(__file__, shim)
        shim.chmod(0o700)
        env = os.environ | {
            "RC_OFFLINE_DOCKER": str(Path(client).resolve(strict=True)),
            "PATH": private + os.pathsep + os.environ["PATH"],
            "OFFLINE": "1",
            "RC_ONLINE_AUDIT": "0",
            "TMPDIR": private,
            "TEMP": private,
            "TMP": private,
            "RUST_TMPDIR": private,
        }
        args = [tool, "build", task, "-b", PROFILES[profile], "--jobs", str(jobs)]
        return subprocess.run(args, cwd=root, env=env).returncode


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("profile", choices=PROFILES)
    cli.add_argument(
        "task",
        choices=(
            "check",
            "builder",
            "builder-backend",
            "frontend",
            "backend",
            "all",
            "test-framework",
            "test-contract",
            "test-integration",
            "test-frontend",
            "test-backend",
            "test",
            "check-package",
            "check-update",
            "package",
            "update",
        ),
    )
    cli.add_argument("--jobs", type=int, default=4)
    args = cli.parse_args()
    if args.jobs < 1:
        cli.error("Expected a positive job count")
    parent = Path(os.environ.get("RUST_TMPDIR") or "/builder/RAN")
    return run(args.task, args.profile, args.jobs, parent)


if __name__ == "__main__":
    try:
        if Path(__file__).name == "docker":
            docker()
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
