#!/usr/bin/python3 -IB
"""Run unmodified Devtool A/C tasks with private temporary paths on an offline host.

Replace the framework's exact /tmp tmpfs for SSH fixtures and label each job.
The framework owns container removal. Keep the mounts and Docker shim until
its detached controllers have exited and this run's containers are gone.
"""

import argparse
from contextlib import contextmanager
import ctypes
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

PROFILES = {"A": "config-origin-backend-origin-frontend", "C": "config-rust-backend-origin-frontend"}
TOOL = "ae5d17509367544061f9fee72266a2ba66e41a46b4a45afe963d9c92f6027595"
LABEL = "org.codex-rc.offline-run"
# Allow both controller removal attempts (5s each), attach shutdown and Docker --rm.
DRAIN_SECONDS = 20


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
    if any(arg.split("=")[0] in ("--label", "--label-file") or arg.startswith("-l") for arg in flags):
        raise ValueError("Unexpected labels on a framework job")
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
        args[1:1] = ["--label", os.environ["RC_OFFLINE_LABEL"]]
    os.execv(os.environ["RC_OFFLINE_DOCKER"], ["docker", *args])


@contextmanager
def supervision(interrupt):
    # This Linux CLI launches only Devtool. Its _container.py helpers run in
    # separate sessions and can still be inside docker create when Devtool exits.
    if sys.platform != "linux":
        raise ValueError("Offline builds require Linux")
    prctl = ctypes.CDLL(None).prctl
    set_reaper, get_reaper = 36, 37  # PR_SET_CHILD_SUBREAPER, PR_GET_CHILD_SUBREAPER
    previous = ctypes.c_int()
    if prctl(get_reaper, ctypes.byref(previous), 0, 0, 0) or prctl(set_reaper, 1, 0, 0, 0):
        raise ValueError("Cannot supervise detached build controllers")
    old = {s: signal.signal(s, interrupt) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        prctl(set_reaper, previous.value, 0, 0, 0)
        for sig, handler in old.items():
            signal.signal(sig, handler)


def drained(private, env):
    deadline = time.monotonic() + DRAIN_SECONDS
    # First close the race with a controller that has not created its job yet.
    while time.monotonic() < deadline:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            break
        if not pid:
            time.sleep(0.05)
    else:
        return False

    if not any(name.startswith("job-") for name in os.listdir(private)):
        return True
    # The controller only warns on failed removal. Include created and stopped
    # containers and never use an ID from a file to remove anything ourselves.
    query = [env["RC_OFFLINE_DOCKER"], "ps", "--all", "--quiet", "--no-trunc"]
    query.extend(["--filter", "label=" + env["RC_OFFLINE_LABEL"]])
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            result = subprocess.run(
                query,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                start_new_session=True,
                timeout=min(remaining, 5),
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode:
            return False
        if not result.stdout:
            return True
        time.sleep(0.2)
    return False


def offline_env(private, client):
    shim = private / "docker"
    shutil.copyfile(__file__, shim)
    shim.chmod(0o700)
    return os.environ | {
        "RC_OFFLINE_DOCKER": str(Path(client).resolve(strict=True)),
        "RC_OFFLINE_LABEL": f"{LABEL}={secrets.token_hex(16)}",
        "PATH": str(private) + os.pathsep + os.environ["PATH"],
        "OFFLINE": "1",
        "RC_ONLINE_AUDIT": "0",
        "TMPDIR": str(private),
        "TEMP": str(private),
        "TMP": str(private),
        "RUST_TMPDIR": str(private),
    }


def run(task, profile, jobs, parent):
    root = Path(__file__).resolve().parents[1]
    tool = root / "devtool"
    if tool.is_symlink() or not tool.is_file() or hashlib.sha256(tool.read_bytes()).hexdigest() != TOOL:
        raise ValueError("Check the pinned Devtool binary")
    client = shutil.which("docker")
    if not client or os.geteuid() == 0:
        raise ValueError("Use an ordinary account with Docker access")
    args = [tool, "build", task, "-b", PROFILES[profile], "--jobs", str(jobs)]
    interrupted = None

    def interrupt(number, _frame):
        nonlocal interrupted
        interrupted = interrupted or number

    with supervision(interrupt):
        private = Path(tempfile.mkdtemp(dir=checked_root(parent), prefix="rc-"))
        safe = True
        status = None
        try:
            env = offline_env(private, client)
            if interrupted:
                return 128 + interrupted
            # Devtool 0.35.14 handles one signal to its entry point and stops
            # host tasks while holding its output lock. Isolate group signals.
            with subprocess.Popen(args, cwd=root, env=env, start_new_session=True) as child:
                safe = False
                forwarded = False
                while True:
                    if interrupted and not forwarded:
                        child.send_signal(interrupted)
                        forwarded = True
                    try:
                        status = child.wait(timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        pass
            try:
                safe = drained(private, env)
            except OSError:
                safe = False
        finally:
            if safe:
                shutil.rmtree(private)
            else:
                print(
                    f"Build cleanup unconfirmed (Devtool status {status}). "
                    f"Kept {private.name} ({env['RC_OFFLINE_LABEL']}). "
                    "Use an independent checkout for retry.",
                    file=sys.stderr,
                )
    if interrupted:
        return 128 + interrupted
    if status < 0:
        return 128 - status
    # Exit 2 can be classified as a missing audit alone. Cleanup failure must
    # block that classification as well as an otherwise successful build.
    if not safe and status in (0, 2):
        return 1
    return status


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
