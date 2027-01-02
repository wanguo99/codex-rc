"""Interrupt a disposable, offline Devtool job and retry through the Rust adapter.

Run explicitly under Linux as a non-root Docker user. No checkout output, Git
index, service, or existing container is used. The fixture copies the pinned
tool, the adapter and the unmodified container controller into its own tree.
"""

from itertools import product
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rust_devtool_offline import LABEL, PROFILES, checked_root

IMAGE = "sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4"
CONFIG = """
[env]
BUILD_JOBS = "1"
[tasks.check]
source_dir = "."
build_dir = "check"
build = "python3 -EsB -m probe"
"""
PROBE = """
import os
from pathlib import Path
from types import SimpleNamespace
from scripts.build.containers import run, workspace

state = Path.cwd() / "state"
task = SimpleNamespace(name="check", build=Path(os.environ["BUILD_DIR"]), offline=True)
(state / "label").write_text(os.environ["RC_OFFLINE_LABEL"])
if (state / "retry").exists():
    command = "echo retry > /signals/result"
else:
    command = "touch /signals/ready; sleep 15; echo late > /signals/result"
with workspace(task, source=False) as work:
    run(task, work, command, builder=IMAGE, mounts=[(state, "/signals", True)])
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def prepare(root, profile):
    for name in ("state", "home", "scratch", "configs/build", "scripts/build"):
        (root / name).mkdir(mode=0o700, parents=True)
    for path in (
        "devtool",
        "scripts/rust_devtool_offline.py",
        "scripts/build/common.py",
        "scripts/build/containers.py",
        "scripts/build/_container.py",
    ):
        shutil.copy(ROOT / path, root / path)
    configs = root / "configs/build"
    (configs / "build-baseline.toml").write_text(CONFIG)
    (configs / (PROFILES[profile] + ".toml")).write_text('include = "build-baseline.toml"\n')
    (root / "probe.py").write_text(f"IMAGE = {IMAGE!r}\n" + PROBE)


def job_ids(state, env):
    label = (state / "label").read_text()
    require(re.fullmatch(re.escape(LABEL) + "=[0-9a-f]{32}", label), "Unexpected job label")
    return subprocess.check_output(
        ["docker", "ps", "--all", "--quiet", "--no-trunc", "--filter", "label=" + label],
        env=env,
        timeout=5,
    ).splitlines()


def attempt(root, env, cmd, timeout):
    # A TimeoutExpired must take the normal interruption path. Killing only
    # the CLI could otherwise leave a detached controller behind.
    with subprocess.Popen(
        cmd, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True
    ) as worker:
        try:
            output, _ = worker.communicate(timeout=timeout)
            return worker.returncode, output
        finally:
            if worker.poll() is None:
                worker.terminate()
                worker.communicate()


def exercise(root, profile, group, number):
    prepare(root, profile)
    state, scratch = root / "state", root / "scratch"
    env = dict(PATH=os.defpath, HOME=str(root / "home"), LANG="C.UTF-8")
    env.update(dict.fromkeys(("TMPDIR", "TMP", "TEMP", "RUST_TMPDIR"), str(scratch)))
    cmd = [sys.executable, "-IB", "scripts/rust_devtool_offline.py", profile, "check", "--jobs", "1"]
    with subprocess.Popen(cmd, cwd=root, env=env, start_new_session=True) as worker:
        try:
            deadline = time.monotonic() + 30
            while not (state / "ready").exists():
                require(worker.poll() is None and time.monotonic() < deadline, "Job did not start")
                time.sleep(0.05)
            ids = job_ids(state, env)
            require(len(ids) == 1 and re.fullmatch(rb"[0-9a-f]{64}", ids[0]), "Expected one running job")
            status, output = attempt(root, env, cmd, timeout=5)
            require(status == 2 and b"output busy" in output, "Missing output lock")
            require(worker.poll() is None and os.getpgid(worker.pid) == worker.pid, "Job ended too early")
            if group:
                os.killpg(worker.pid, number)
            else:
                worker.send_signal(number)
            require(worker.wait(timeout=30) == 128 + number, "Interrupted exit status changed")
        finally:
            if worker.poll() is None:
                worker.terminate()
    require(not job_ids(state, env), "Interrupted container still present")
    require(not any(scratch.iterdir()), "Interrupted mount or adapter not drained")
    require(not (state / "result").exists(), "Interrupted job completed a late write")
    (state / "retry").touch()
    status, _ = attempt(root, env, cmd, timeout=45)
    require(status == 0, "Retry failed")
    require(not job_ids(state, env) and not any(scratch.iterdir()), "Retry leaked resources")
    require((state / "result").read_text() == "retry\n", "Missing retry result")
    print("PASS", profile, "group" if group else "entry", number.name, 128 + number, flush=True)


def main():
    parent = checked_root(Path(os.environ.get("RUST_TMPDIR") or "/builder/RAN"))
    require(os.geteuid() != 0, "Use an ordinary account")
    os.umask(0o077)
    for profile, group, number in product(PROFILES, (False, True), (signal.SIGINT, signal.SIGTERM)):
        folder = Path(tempfile.mkdtemp(dir=parent, prefix="rc-interrupt-"))
        try:
            exercise(folder, profile, group, number)
        finally:
            # A failure to confirm controller cleanup leaves an owned directory
            # for inspection. Never remove a possibly active bind mount.
            scratch = folder / "scratch"
            if scratch.exists() and any(scratch.iterdir()):
                print("Unconfirmed cleanup in " + folder.name, file=sys.stderr)
            else:
                shutil.rmtree(folder)


if __name__ == "__main__":
    main()
