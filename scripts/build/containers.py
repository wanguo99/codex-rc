"""Start isolated jobs from frozen inputs. No Docker socket in project containers."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from .common import private, require


@contextmanager
def workspace(task, *, source=True):
    base = private(task.build / "scratch")
    with tempfile.TemporaryDirectory(dir=base) as scratch:
        work = Path(scratch)
        for name in ("home", "tmp", "result"):
            (work / name).mkdir()
        (work / "passwd").write_text(
            "root:x:0:0:root:/root:/bin/bash\n"
            f"builder:x:{os.getuid()}:{os.getgid()}:builder:/work/home:/bin/bash\n"
            "nobody:x:65534:65534::/:/bin/false\n"
        )
        if source:
            shutil.copytree(task.src, work / "src")
        else:
            (work / "src").mkdir()
        yield work


def image(task, rust=False):
    name = "builder-backend" if rust else "builder"
    return task.current(task.output / "build" / name / "image.json")["image"]


def mount(path, destination, writable):
    require(
        path.is_absolute() and path.resolve(strict=True) == path and "," not in str(path),
        f"Bad bind mount: {path.name}",
    )
    return ["--mount", f"type=bind,src={path},dst={destination}" + ("" if writable else ",readonly")]


def _supervise(args, build):
    # Devtool may kill its host task before Python can run a finally block.
    # The separate session outlives that signal. Its only writer is this task.
    cancelled = None

    def interrupt(number, _frame):
        nonlocal cancelled
        cancelled = cancelled or number

    old = {s: signal.signal(s, interrupt) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        worker = Path(__file__).with_name("_container.py")
        with subprocess.Popen(
            [sys.executable, "-IB", worker, build], stdin=subprocess.PIPE, start_new_session=True
        ) as child:
            child.stdin.write(json.dumps(args).encode() + b"\n")
            child.stdin.flush()
            while not cancelled:
                try:
                    child.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    pass
            # Closing stdin signals cancellation, including when the task was killed.
            child.stdin.close()
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)
    if cancelled:
        raise SystemExit(128 + cancelled)
    if child.returncode:
        raise subprocess.CalledProcessError(child.returncode, ["docker"])


def run(task, work, command, *, builder=None, network=False, env=None, mounts=(), label="job"):
    """Only dependency preparation and explicit audits may request networking."""
    selected = builder or image(task)
    require(re.fullmatch("sha256:[0-9a-f]{64}", selected), "Expected a resolved local image ID")
    require(not network or label in {"install", "audit"}, "Unexpected networked job")
    require(
        not (task.offline and network and label == "install"), "Offline dependency installation requested"
    )
    args = [
        "--init",
        "--rm",
        "--pull=never",
        "--platform=linux/amd64",
        "--read-only",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--shm-size=1g",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,mode=1777",
        "--workdir",
        "/work/src",
        *mount(work, "/work", True),
        *mount(work / "passwd", "/etc/passwd", False),
    ]
    if network:
        for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "no_proxy", "NO_PROXY"):
            if name in os.environ:
                args.extend(["--env", name])
    else:
        args.extend(["--network", "none"])
    for path, target, writable in mounts:
        args.extend(mount(path, target, writable))
    variables = {
        "HOME": "/work/home",
        "TMPDIR": "/work/tmp",
        "TMP": "/work/tmp",
        "TEMP": "/work/tmp",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": "/work/src/backend",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PLAYWRIGHT_BROWSERS_PATH": "/work/browsers",
        "BUILD_JOBS": os.environ["BUILD_JOBS"],
        "CARGO_BUILD_JOBS": os.environ["BUILD_JOBS"],
        "CARGO_NET_OFFLINE": "true",
        "npm_config_offline": "false" if network else "true",
        "npm_config_cache": "/work/npm",
        "npm_config_update_notifier": "false",
    }
    for name, value in (variables | (env or {})).items():
        args.extend(["--env", f"{name}={value}"])
    args.extend(
        [
            selected,
            "bash",
            "-euo",
            "pipefail",
            "-c",
            "umask 077\nexport PATH=/work/venv/bin:$PATH\n" + command,
        ]
    )
    started = time.monotonic()
    try:
        _supervise(args, task.build)
    finally:
        print(f"{task.name}/{label} {time.monotonic() - started:.1f}s", flush=True)
