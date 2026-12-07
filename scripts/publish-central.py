#!/usr/bin/env python3
"""Publish a trusted Central main branch as its existing service account.

No sudo, service registration, credential changes, or live Codex operations.
The optional administrator-installed launcher selects the fixed local deployment.
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import fcntl
import hashlib
import io
import json
import os
import pwd
import re
import signal
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from contextlib import contextmanager, closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener, Request

SHA = re.compile(r"[0-9a-f]{40}")
RC = "codex-rc.service"
FRPC = "codex-rc-frpc.service"
BACKEND_PATHS = (
    "backend",
    "requirements.lock",
    "requirements.txt",
    "docs/api-v2.json",
    "docs/events-v2.json",
)
FRONTEND_PATHS = ("frontend",)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(*args, capture=False, env=None, cwd=None, timeout=900):
    result = subprocess.run(
        args, check=True, text=True, capture_output=capture, env=env, cwd=cwd, timeout=timeout
    )
    return result.stdout.strip() if capture else None


def commit_at(path):
    value = path.read_text().strip()
    require(SHA.fullmatch(value), "Invalid release provenance")
    return value


def prop(unit, key):
    return run("systemctl", "--user", "show", unit, "-p", key, "--value", capture=True, timeout=15)


def active_release(root):
    current = root / "current"
    require(current.is_symlink(), "Current is not a managed release link")
    active = current.resolve(strict=True)
    require(active.parent == root / "releases" and active.is_dir(), "Invalid current release")
    return active


@contextmanager
def release_lock(root):
    fd = os.open(root / "publish.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def fetch_branch(root, remote):
    mirror = root / "release-source.git"
    if not mirror.exists():
        run("git", "init", "--bare", str(mirror))
    require(mirror.is_dir() and not mirror.is_symlink(), "Invalid release source repository")
    run("git", "-C", str(mirror), "fetch", "--no-tags", remote, "refs/heads/main:refs/heads/main")
    commit = run("git", "-C", str(mirror), "rev-parse", "refs/heads/main^{commit}", capture=True)
    require(SHA.fullmatch(commit), "Invalid remote revision")
    return mirror, commit


def changed(mirror, old, new, paths):
    run("git", "-C", str(mirror), "merge-base", "--is-ancestor", old, new)
    return bool(run("git", "-C", str(mirror), "diff", "--name-only", old, new, "--", *paths, capture=True))


def release_kind(mirror, active, commit):
    backend = commit_at(active / ".ready")
    marker = active / "frontend/.frontend-release"
    frontend = commit_at(marker) if marker.exists() else backend
    front_changed = changed(mirror, frontend, commit, FRONTEND_PATHS)
    if changed(mirror, backend, commit, BACKEND_PATHS):
        return "backend"
    return "static" if front_changed else "unchanged"


def state_check(state, *, require_idle=True):
    with closing(
        sqlite3.connect((state / "central.sqlite3").as_uri() + "?mode=ro", uri=True, timeout=5)
    ) as db:
        require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "Database integrity check failed")
        pending = db.execute(
            "SELECT count(*) FROM central_operations WHERE state IN ('submitting','awaiting_confirmation')"
        ).fetchone()[0]
        if require_idle:
            require(pending == 0, "In-flight RC operations; retry later")
        return db.execute("PRAGMA user_version").fetchone()[0]


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.publish-", delete=False
    ) as target:
        temp = Path(target.name)
        try:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def exchange(left, right):
    require(
        left.is_dir() and right.is_dir() and not left.is_symlink() and not right.is_symlink(),
        "Invalid static directories",
    )
    require(left.stat().st_dev == right.stat().st_dev, "Static release must be on the same filesystem")
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(left), -100, os.fsencode(right), 2):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def switch(root, release):
    require(release.parent == root / "releases" and (release / ".ready").is_file(), "Invalid backend release")
    temp = root / f".current-publish-{os.getpid()}"
    temp.symlink_to(release, target_is_directory=True)
    os.replace(temp, root / "current")


def python_env(release, root):
    return os.environ | {
        "PYTHONPATH": str(release / "backend"),
        "CODEX_RC_CENTRAL_DIR": str(root / "state/central"),
        "HOME": str(root / "state/service-home"),
    }


def runtime_pid(expected):
    pid = prop(RC, "MainPID")
    require(pid.isdecimal() and int(pid) > 0 and prop(RC, "ActiveState") == "active", "RC is not running")
    require((Path("/proc") / pid / "cwd").resolve(strict=True) == expected, "Unexpected RC working directory")
    return pid


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).digest()


def record_publish(root, caller, commit, kind, result):
    # Private audit metadata only. Never put build output or credentials here.
    record = dict(time=int(time.time()), caller=caller, commit=commit, kind=kind, result=result)
    fd = os.open(
        root / "state/publish-events.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(fd, "a", encoding="utf-8") as log:
        log.write(json.dumps(record, ensure_ascii=True) + "\n")


async def health_probe(root, release):
    # Executed using the verified release's installed Python dependencies.
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidStatus

    config = tomllib.loads((root / "config/central.toml").read_text())
    context = ssl.create_default_context(cafile=config["tls_cert"])
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    dist = release / "frontend/dist"
    index = (dist / "index.html").read_bytes()
    assets = {
        "/assets/" + name
        for name in (release / ".build-assets").read_text().splitlines()
        if name.endswith((".js", ".css"))
    }
    assets.update(path.decode() for path in re.findall(rb'(?:src|href)="(/assets/[^"\s]+)"', index))
    retention = release / "frontend/.static-asset-retention.json"
    if retention.exists():
        retained = json.loads(retention.read_text())["retained"]
        for extension in (".js", ".css"):
            sample = next(
                (
                    item["name"]
                    for item in retained
                    if item["name"].startswith("SessionWorkspace-") and item["name"].endswith(extension)
                ),
                None,
            )
            if sample:
                assets.add("/assets/" + sample)

    def get(origin, path, expected=200):
        try:
            with opener.open(
                Request(origin + path, headers={"Accept-Encoding": "identity"}), timeout=12
            ) as response:
                require(response.status == expected, "Unexpected HTTP status")
                return response.read()
        except HTTPError as error:
            require(error.code == expected, f"Unexpected HTTP status {error.code}")
            return b""

    for number, origin in enumerate(config["origins"], 1):
        require(b'"status":"ready"' in get(origin, "/api/v2/health/ready"), "RC not ready")
        require(get(origin, "/") == index and get(origin, "/central/") == index, "Unexpected static release")
        get(origin, "/api/v2/targets", 401)
        get(origin, "/api/v1/threads", 404)
        require(get(origin, "/sw.js") == (dist / "sw.js").read_bytes(), "Unexpected service worker")
        for path in sorted(assets):
            require(get(origin, path) == (dist / path.lstrip("/")).read_bytes(), "Unexpected public asset")
        try:
            async with connect(
                origin.replace("https://", "wss://", 1) + "/api/v2/events",
                ssl=context,
                origin=origin,
                open_timeout=12,
                proxy=None,
            ):
                raise RuntimeError("Anonymous WebSocket accepted")
        except InvalidStatus as error:
            require(error.response.status_code == 403, "Unexpected WebSocket status")
        print(f"PASS HTTPS origin {number}: readiness, anonymous HTTP/WSS, {len(assets)} assets", flush=True)
    require(bool(config["origins"]), "No configured HTTPS origins")


def verify(root, release, frpc, config_hash, pid=None):
    actual = runtime_pid(release)
    if pid is not None:
        require(actual == pid, "RC process unexpectedly changed")
    require(prop(FRPC, "MainPID") == frpc and prop(FRPC, "ActiveState") == "active", "FRPC changed")
    require(file_hash(root / "config/central.toml") == config_hash, "Production configuration changed")
    run(
        str(release / ".venv/bin/python"),
        "-I",
        str(Path(__file__).resolve()),
        "--root",
        str(root),
        "--probe",
        str(release),
        timeout=600,
    )


def build_candidate(root, mirror, commit, kind):
    parent = root / ("releases" if kind == "backend" else "static-releases")
    candidate = parent / commit[:12]
    if candidate.exists():
        candidate = parent / f"{commit[:12]}-{time.time_ns()}"
    candidate.mkdir(mode=0o700)
    archive = subprocess.run(
        ["git", "-C", str(mirror), "archive", commit], check=True, capture_output=True, timeout=120
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        for entry in tar.getmembers():
            require(entry.isfile() or entry.isdir(), "Unsupported archive member")
        tar.extractall(candidate, filter="data")
    frontend = str(candidate / "frontend")
    run("npm", "--prefix", frontend, "ci", "--prefer-offline", "--no-audit", "--no-fund")
    for task in (
        "build",
        "quality:types",
        "quality:budget",
        "format:check",
        "test:domain",
        "test:assets",
        "test:auth-inventory",
        "test:theme",
        "test:tabs",
        "test:workspace:domains",
        "test:accessibility",
        "test:workspace",
    ):
        run("npm", "--prefix", frontend, "run", task)
    if kind == "backend":
        run(sys.executable, "-m", "venv", str(candidate / ".venv"))
        py = str(candidate / ".venv/bin/python")
        run(py, "-m", "pip", "install", "-r", str(candidate / "requirements.lock"))
        run(py, "-m", "pip", "check")
        run(
            py,
            "-B",
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-q",
            cwd=candidate,
            env=os.environ | {"PYTHONPATH": str(candidate / "backend")},
        )
    (candidate / ".build-assets").write_text(
        "\n".join(sorted(p.name for p in (candidate / "frontend/dist/assets").iterdir() if p.is_file()))
        + "\n"
    )
    (candidate / "frontend/.frontend-release").write_text(commit + "\n")
    return candidate


def retain_assets(active, candidate):
    run(
        "node",
        str(candidate / "frontend/scripts/retain-assets.mjs"),
        str(active / "frontend/dist"),
        str(candidate / "frontend/dist"),
        "--apply",
    )


def publish_static(root, active, candidate, commit, frpc, config_hash, pid):
    for name in ("api-v2.json", "events-v2.json"):
        require(
            (active / "docs" / name).read_bytes() == (candidate / "docs" / name).read_bytes(),
            "Frontend contract differs from running backend",
        )
    checkpoint = root / "state/static-release-checkpoints" / ("pre-" + candidate.name)
    checkpoint.mkdir(mode=0o700, parents=True)
    names = (".build-assets", "frontend/.static-asset-retention.json", "frontend/.frontend-release")
    saved = {name: (active / name).read_bytes() if (active / name).exists() else None for name in names}
    for index, data in enumerate(saved.values()):
        if data is not None:
            (checkpoint / f"metadata-{index}").write_bytes(data)
    (checkpoint / "backend-release").write_text(active.name + "\n")
    (checkpoint / "previous-frontend-release").write_bytes(
        saved[names[-1]] or (active / ".ready").read_bytes()
    )
    (checkpoint / "previous-index.html").write_bytes((active / "frontend/dist/index.html").read_bytes())
    state_check(root / "state/central")
    require(runtime_pid(active) == pid, "RC changed during preparation")
    left, right = active / "frontend/dist", candidate / "frontend/dist"
    exchange(left, right)
    try:
        for name in names:
            write_atomic(active / name, (candidate / name).read_bytes())
        verify(root, active, frpc, config_hash, pid)
    except BaseException:
        exchange(left, right)
        for name, data in saved.items():
            if data is None:
                (active / name).unlink(missing_ok=True)
            else:
                write_atomic(active / name, data)
        verify(root, active, frpc, config_hash, pid)
        print("Verified static rollback", flush=True)
        raise
    previous = candidate / "previous-dist"
    right.rename(previous)
    (checkpoint / "previous-dist").write_text(str(previous) + "\n")
    (checkpoint / "active-frontend-release").write_text(commit + "\n")


def publish_backend(root, active, candidate, commit, frpc, config_hash, pid):
    state = root / "state/central"
    py = str(candidate / ".venv/bin/python")
    version = state_check(state)
    schema = run(
        py,
        "-B",
        "-c",
        "from codex_rc.central.repository import SCHEMA_VERSION; print(SCHEMA_VERSION)",
        env=python_env(candidate, root),
        capture=True,
    )
    require(schema == str(version), "Schema migration requires separate maintenance and recovery validation")
    run(
        py,
        "-m",
        "codex_rc",
        "--mode",
        "central",
        "--config",
        str(root / "config/central.toml"),
        "--check",
        env=python_env(candidate, root),
    )
    checkpoint = root / "state/release-checkpoints" / ("pre-" + candidate.name)
    checkpoint.mkdir(mode=0o700, parents=True)
    (checkpoint / "previous-release").write_text(str(active) + "\n")
    backup = run(
        str(active / ".venv/bin/python"),
        "-B",
        "-c",
        "from codex_rc.central.backup import backup_central,verify_backup; p=backup_central(); print(p); print(verify_backup(p))",
        env=python_env(active, root),
        capture=True,
    )
    lines = backup.splitlines()
    require(len(lines) >= 2 and lines[-1] == str(version), "Backup verification failed")
    (checkpoint / "backup-path").write_text(lines[-2] + "\n")
    (candidate / ".ready").write_text(commit + "\n")
    require(state_check(state) == version and runtime_pid(active) == pid, "RC changed during preparation")
    require(
        file_hash(root / "config/central.toml") == config_hash, "Configuration changed during preparation"
    )
    switch(root, candidate)
    try:
        run("systemctl", "--user", "restart", RC, timeout=60)
        for _ in range(30):
            try:
                runtime_pid(candidate)
                break
            except (RuntimeError, OSError):
                time.sleep(1)
        time.sleep(3)
        verify(root, candidate, frpc, config_hash)
        require(state_check(state, require_idle=False) == version, "Unexpected database schema")
    except BaseException:
        # Never restore an old DB over new user data. Refuse an automatic rollback
        # if an unexpected migration made the older backend incompatible.
        with closing(sqlite3.connect((state / "central.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
            require(
                db.execute("PRAGMA user_version").fetchone()[0] == version,
                "Database schema changed; manual recovery required",
            )
        switch(root, active)
        run("systemctl", "--user", "restart", RC, timeout=60)
        time.sleep(4)
        verify(root, active, frpc, config_hash)
        print("Verified backend rollback without replacing live database", flush=True)
        raise
    (checkpoint / "active-release").write_text(candidate.name + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--remote", default="git@github.com:wanguo99/codex-rc.git")
    parser.add_argument(
        "--check", action="store_true", help="Fetch and verify current release, without building or deploying"
    )
    parser.add_argument("--probe", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(
        os.geteuid() != 0 and root.stat().st_uid == os.geteuid() and root.stat().st_mode & 0o077 == 0,
        "Run as the private deployment owner, never root",
    )
    os.umask(0o077)
    if args.probe:
        require(args.probe.resolve().parent == root / "releases", "Invalid health probe release")
        asyncio.run(health_probe(root, args.probe.resolve()))
        return
    # Do not inherit caller-controlled Git, npm, Python or service-bus configuration.
    owner = pwd.getpwuid(os.geteuid())
    caller = os.environ.get("SUDO_USER", owner.pw_name)
    require(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,63}", caller), "Invalid publisher identity")
    os.environ.clear()
    os.environ.update(
        HOME=owner.pw_dir,
        USER=owner.pw_name,
        LOGNAME=owner.pw_name,
        PATH="/usr/local/bin:/usr/bin:/bin",
        LANG="C.UTF-8",
        XDG_RUNTIME_DIR=f"/run/user/{owner.pw_uid}",
        DBUS_SESSION_BUS_ADDRESS=f"unix:path=/run/user/{owner.pw_uid}/bus",
        GIT_TERMINAL_PROMPT="0",
        GIT_SSH_COMMAND="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes",
        CI="true",
    )
    with release_lock(root):
        active = active_release(root)
        pid = runtime_pid(active)
        frpc = prop(FRPC, "MainPID")
        require(
            frpc.isdecimal() and int(frpc) > 0 and prop(FRPC, "ActiveState") == "active",
            "FRPC is not running",
        )
        config_hash = file_hash(root / "config/central.toml")
        mirror, commit = fetch_branch(root, args.remote)
        kind = release_kind(mirror, active, commit)
        print(f"Publisher {caller}: remote main {commit[:12]}, plan {kind}", flush=True)
        result = "failed"
        record_publish(root, caller, commit, kind, "started")
        try:
            if args.check or kind == "unchanged":
                verify(root, active, frpc, config_hash, pid)
                print("No service changes" if args.check else "Already up to date", flush=True)
                result = "checked" if args.check else "unchanged"
                return
            candidate = build_candidate(root, mirror, commit, kind)
            retain_assets(active, candidate)
            require(
                file_hash(root / "config/central.toml") == config_hash,
                "Configuration changed during preparation",
            )
            if kind == "static":
                publish_static(root, active, candidate, commit, frpc, config_hash, pid)
            else:
                publish_backend(root, active, candidate, commit, frpc, config_hash, pid)
            result = "published"
            print(f"PASS published {commit[:12]} ({kind})", flush=True)
        finally:
            record_publish(root, caller, commit, kind, result)


if __name__ == "__main__":

    def interrupted(_signum, _frame):
        raise InterruptedError("Release interrupted")

    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, sqlite3.Error) as error:
        print(f"Release failed: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(1)
