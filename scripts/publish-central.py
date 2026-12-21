#!/usr/bin/env python3
"""Build a locally tested Central commit and switch the managed Linux binary."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import pwd
import re
import runpy
import shutil
import signal
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

SHA = re.compile(r"[0-9a-f]{40}")
RC = "codex-rc.service"
FRPC = "codex-rc-frpc.service"
RUNTIME_PATHS = (
    "backend",
    "frontend",
    "requirements.lock",
    "requirements-package-probe.txt",
    "examples/central.toml",
    "scripts/platform-central-entry.py",
    "scripts/build-platform-probe.py",
    "scripts/build-portable-sqlite.py",
    "docs/api-v2.json",
    "docs/events-v2.json",
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(*args, capture=False, env=None, cwd=None, timeout=900):
    result = subprocess.run(
        args, check=True, text=True, capture_output=capture, env=env, cwd=cwd, timeout=timeout
    )
    return result.stdout.strip() if capture else None


def prop(unit, key):
    return run("systemctl", "--user", "show", unit, "-p", key, "--value", capture=True, timeout=15)


def service(action):
    run("systemctl", "--user", action, RC, timeout=60)


@contextmanager
def release_lock(root):
    fd = os.open(root / "publish.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def local_source(root, *, expected=None):
    """Both launchers use the same owner-selected checkout, never the caller's cwd."""
    binding = root / "config/release-source"
    require(
        binding.is_file()
        and not binding.is_symlink()
        and binding.stat().st_uid == os.geteuid()
        and not binding.stat().st_mode & 0o077,
        "Missing or unsafe private config/release-source",
    )
    source = Path(binding.read_text(encoding="utf-8").strip())
    require(source.is_absolute() and source == source.resolve(strict=True), "Expected a canonical local path")
    for path in (source, source / ".git"):
        require(
            path.is_dir() and not path.is_symlink() and path.stat().st_uid == os.geteuid(),
            "Expected the service owner's local checkout",
        )
    git = ("git", "-C", str(source))
    commit = run(*git, "rev-parse", "--verify", "refs/heads/main^{commit}", capture=True)
    require(
        SHA.fullmatch(commit) and run(*git, "rev-parse", "HEAD", capture=True) == commit,
        "Select the tested local main revision before publishing",
    )
    require(
        not run(*git, "status", "--porcelain", "--", *RUNTIME_PATHS, "scripts", "tests", capture=True),
        "Commit local source and test changes before publishing",
    )
    revision = source, commit
    require(expected is None or revision == expected, "Local release source changed during build")
    return revision


def changed(repository, old, new):
    run("git", "-C", str(repository), "merge-base", "--is-ancestor", old, new)
    return bool(
        run("git", "-C", str(repository), "diff", "--name-only", old, new, "--", *RUNTIME_PATHS, capture=True)
    )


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


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.name}.publish-", delete=False
    ) as target:
        temp = Path(target.name)
        try:
            target.write(data)
            os.fchmod(target.fileno(), mode)
            target.flush()
            os.fsync(target.fileno())
            os.replace(temp, path)
            sync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def stage_binary(source, target):
    require(not target.exists() and not target.is_symlink(), "Unresolved staged binary")
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst)
        os.fchmod(dst.fileno(), 0o700)
        dst.flush()
        os.fsync(dst.fileno())
    sync_dir(target.parent)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package_info(binary):
    require(binary.is_file() and not binary.is_symlink(), "Missing or invalid managed executable")
    info = json.loads(run(str(binary), "--package-info", capture=True, timeout=70))
    require(
        SHA.fullmatch(info["commit"]) and type(info["schemaVersion"]) is int, "Invalid package provenance"
    )
    return info


def config_env(root):
    return os.environ | {
        "CODEX_RC_CENTRAL_DIR": str(root / "state/central"),
        "HOME": str(root / "state/service-home"),
    }


def config_command(root, binary, *args, capture=False):
    return run(
        str(binary),
        *args,
        "-c",
        str(root / "config/central.toml"),
        env=config_env(root),
        capture=capture,
        timeout=600,
    )


def runtime_pid(root, binary):
    pid = prop(RC, "MainPID")
    require(pid.isdecimal() and int(pid) > 0 and prop(RC, "ActiveState") == "active", "RC is not running")
    proc = Path("/proc") / pid
    require(
        (proc / "cwd").resolve(strict=True) == root and os.path.samefile(proc / "exe", binary),
        "Unexpected RC executable or working directory",
    )
    return pid


def verify(root, binary, frpc, config_hash, pid=None):
    actual = runtime_pid(root, binary)
    if pid is not None:
        require(actual == pid, "RC process unexpectedly changed")
    require(prop(FRPC, "MainPID") == frpc and prop(FRPC, "ActiveState") == "active", "FRPC changed")
    require(file_hash(root / "config/central.toml") == config_hash, "Production configuration changed")
    config_command(root, binary, "--probe-service")


def wait_ready(root, binary, frpc, config_hash):
    config = tomllib.loads((root / "config/central.toml").read_text())
    certificate = Path(config.get("tls_cert", root / "state/central/tls.crt"))
    if not certificate.is_absolute():
        certificate = root / "config" / certificate
    context = ssl.create_default_context(cafile=str(certificate))
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    url = f"https://127.0.0.1:{config.get('port', 6202)}/api/v2/health/ready"
    for _ in range(45):
        try:
            runtime_pid(root, binary)
            with opener.open(url, timeout=2) as response:
                if response.status == 200:
                    break
        except (RuntimeError, OSError):
            pass
        time.sleep(1)
    verify(root, binary, frpc, config_hash)


def record_publish(root, caller, commit, kind, result):
    record = dict(time=int(time.time()), caller=caller, commit=commit, kind=kind, result=result)
    fd = os.open(
        root / "state/publish-events.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(fd, "a", encoding="utf-8") as log:
        log.write(json.dumps(record, ensure_ascii=True) + "\n")


def verify_build_dependencies(py, source):
    # Check the tested local environment without installing packages, reading
    # remote wheel links or mutating the developer's virtual environment.
    pins = [
        line.strip()
        for name in ("requirements.lock", "requirements-package-probe.txt")
        for line in (source / name).read_text().splitlines()
        if line.strip() and not line.startswith(("#", "--find-links "))
    ]
    run(py, "-I", "-m", "pip", "install", "--dry-run", "--no-index", "--no-deps", "--quiet", *pins)
    run(py, "-I", "-m", "pip", "check")


def build_candidate(build, repository, commit, previous_dist, previous_commit):
    source = build / "source"
    # Snapshot the exact tested commit without fetching or sharing mutable files.
    run("git", "clone", "--local", "--no-hardlinks", "--no-checkout", str(repository), str(source))
    run("git", "-C", str(source), "checkout", "--detach", commit)
    py = str(repository / ".venv/bin/python")
    verify_build_dependencies(py, source)
    run(
        sys.executable,
        str(source / "scripts/build-portable-sqlite.py"),
        str(build / "sqlite"),
        "--source-cache",
        str(build.parent / "build-cache"),
    )
    frontend = source / "frontend"
    run("npm", "--prefix", str(frontend), "ci", "--offline", "--no-audit", "--no-fund")
    for task in ("build", "quality:budget"):
        run("npm", "--prefix", str(frontend), "run", task, env=os.environ | {"VITE_CODEX_RC_BUILD": commit})
    # Public fingerprints come from the actual prior package, not a stale source build.
    run(
        "node",
        str(frontend / "scripts/prepare-portable-release.mjs"),
        str(previous_dist),
        str(frontend / "dist"),
        previous_commit,
        commit,
    )
    env = os.environ | {"PYTHONPATH": str(source / "backend")}
    run(py, "-B", str(source / "scripts/check-api-compat.py"), cwd=source, env=env)
    output = build / "native"
    run(
        py,
        str(source / "scripts/build-platform-probe.py"),
        str(output),
        "--candidate",
        "--sqlite-library",
        str(build / "sqlite/libsqlite3.so.0"),
    )
    candidate = output / "codex-rc-linux-amd64"
    info = package_info(candidate)
    evidence = json.loads((output / "evidence.json").read_text())
    require(
        info["commit"] == commit
        and info["previousCommit"] == previous_commit
        and evidence["packageSha256"] == file_hash(candidate)
        and not evidence["trackedSourceModified"],
        "Candidate provenance differs",
    )
    run(
        py,
        "-B",
        str(source / "scripts/portable-bundle-smoke.py"),
        str(candidate),
        "--config-template",
        str(source / "examples/central.toml"),
        cwd=source,
        env=env,
    )
    return candidate


def backup(root, binary, version):
    output = config_command(root, binary, "backup", capture=True)
    match = re.fullmatch(r"Private backup verified: (central-[A-Za-z0-9_.-]+)", output)
    require(match, "Backup creation did not return a private snapshot")
    path = root / "state/central/backups" / match[1]
    output = config_command(root, binary, "verify-backup", "--backup-dir", str(path), capture=True)
    require(output == f"Isolated restoration verified; source schema {version}", "Backup verification failed")
    return path


def assert_no_transaction(root):
    for name in ("codex-rc.new", "codex-rc.old", "publish-transaction.json"):
        path = root / name
        require(
            not path.exists() and not path.is_symlink(),
            "Unresolved prior publication; inspect retained transaction before retry",
        )


def publish_binary(root, candidate, commit, frpc, config_hash, pid, *, gate=None, notify=None):
    binary, new, old = (root / name for name in ("codex-rc", "codex-rc.new", "codex-rc.old"))
    journal = root / "publish-transaction.json"
    state = root / "state/central"
    assert_no_transaction(root)
    version = state_check(state)
    require(
        package_info(candidate)["schemaVersion"] == version,
        "Schema migration requires separate maintenance and recovery validation",
    )
    config_command(root, candidate, "--check")
    require(
        runtime_pid(root, binary) == pid and file_hash(root / "config/central.toml") == config_hash,
        "Service changed during preparation",
    )
    switched = stopped = False
    try:
        stage_binary(candidate, new)
        os.link(binary, old)
        write_atomic(
            journal,
            json.dumps(
                {"from": package_info(old)["commit"], "to": commit, "schema": version, "phase": "prepared"}
            ).encode(),
        )
        require(
            state_check(state) == version and runtime_pid(root, binary) == pid,
            "RC changed during preparation",
        )
        if gate:
            gate()
        if notify:
            notify("restarting")
        stopped = True
        service("stop")
        require(state_check(state) == version, "RC state changed before switch")
        snapshot = backup(root, new, version)
        require(
            file_hash(root / "config/central.toml") == config_hash and prop(FRPC, "MainPID") == frpc,
            "Configuration or FRPC changed during switch",
        )
        write_atomic(
            journal,
            json.dumps(
                {"to": commit, "schema": version, "backup": snapshot.name, "phase": "switching"}
            ).encode(),
        )
        os.replace(new, binary)
        switched = True
        sync_dir(root)
        service("start")
        wait_ready(root, binary, frpc, config_hash)
        require(state_check(state, require_idle=False) == version, "Unexpected database schema")
    except BaseException:
        if stopped:
            service("stop")
            require(
                state_check(state, require_idle=False) == version,
                "Database schema changed; manual recovery required",
            )
            if switched:
                os.replace(old, binary)
                sync_dir(root)
            service("start")
            wait_ready(root, binary, frpc, config_hash)
        old.unlink(missing_ok=True)
        new.unlink(missing_ok=True)
        journal.unlink(missing_ok=True)
        sync_dir(root)
        if stopped and notify:
            notify("rolledBack")
        print("Verified previous binary rollback" if stopped else "Original binary retained", flush=True)
        raise
    # Do not delete the last usable program until every production check succeeded.
    old.unlink()
    journal.unlink()
    sync_dir(root)
    print(f"Verified backup {snapshot.name}; old binary removed", flush=True)


def legacy_release(root):
    current = root / "current"
    require(current.is_symlink(), "No managed source deployment to migrate")
    active = current.resolve(strict=True)
    require(active.parent == root / "releases" and active.is_dir(), "Unexpected legacy release directory")
    return active


def legacy_pid(active):
    pid = prop(RC, "MainPID")
    require(pid.isdecimal() and int(pid) > 0 and prop(RC, "ActiveState") == "active", "RC is not running")
    require(
        (Path("/proc") / pid / "cwd").resolve(strict=True) == active,
        "Unexpected source service working directory",
    )
    return pid


def verify_legacy(root, active, publisher, frpc, config_hash):
    legacy_pid(active)
    require(prop(FRPC, "MainPID") == frpc and prop(FRPC, "ActiveState") == "active", "FRPC changed")
    require(file_hash(root / "config/central.toml") == config_hash, "Production configuration changed")
    run(
        str(active / ".venv/bin/python"),
        "-I",
        str(publisher),
        "--root",
        str(root),
        "--probe",
        str(active),
        timeout=600,
    )


def migrated_unit(root, original):
    text = original.decode("utf-8")
    old = str(root / "current")
    substitutions = {
        f"WorkingDirectory={old}": f"WorkingDirectory={root}",
        f"Environment=PYTHONPATH={old}/backend\n": "",
        f"ExecStart={old}/.venv/bin/python -m codex_rc --mode central --config {root}/config/central.toml": f"ExecStart={root}/codex-rc -c {root}/config/central.toml",
    }
    for before, after in substitutions.items():
        require(text.count(before) == 1, "Service unit differs from the managed source deployment")
        text = text.replace(before, after)
    return text.encode()


def legacy_directories(root):
    # Only the previous publisher's known program/build trees are eligible.
    paths = []
    for name in ("releases", "static-releases"):
        path = root / name
        require(path.is_dir() and not path.is_symlink(), "Unexpected historical build tree")
        for child in path.iterdir():
            require(
                child.is_dir()
                and not child.is_symlink()
                and re.fullmatch(r"[0-9a-f]{12}(?:-[0-9]+|-pre-support-compat)?", child.name),
                "Unexpected historical build directory; inspect before cleanup",
            )
        mounts = run("findmnt", "-rn", "-o", "TARGET", capture=True).splitlines()
        require(
            not any(mount == str(path) or mount.startswith(str(path) + "/") for mount in mounts),
            "Mounted directory in historical builds; inspect before cleanup",
        )
        private = run(
            "find",
            str(path),
            "-type",
            "f",
            "(",
            "-name",
            "central.sqlite3",
            "-o",
            "-name",
            "session-key",
            "-o",
            "-name",
            "vault-key",
            "-o",
            "-name",
            "backup-key",
            ")",
            "-print",
            "-quit",
            capture=True,
        )
        require(not private, "Private state in historical builds; inspect before cleanup")
        paths.append(path)
    return paths


def migrate_switch(root, active, candidate, commit, frpc, config_hash, pid, unit, publisher):
    binary, new = root / "codex-rc", root / "codex-rc.new"
    journal = root / "publish-transaction.json"
    state = root / "state/central"
    original = unit.read_bytes()
    replacement = migrated_unit(root, original)
    old_publisher = publisher.read_bytes()
    require(not binary.exists() and not binary.is_symlink(), "Managed binary already exists")
    assert_no_transaction(root)
    version = state_check(state)
    require(
        package_info(candidate)["schemaVersion"] == version,
        "Schema migration requires separate maintenance and recovery validation",
    )
    config_command(root, candidate, "--check")
    require(
        legacy_pid(active) == pid
        and file_hash(root / "config/central.toml") == config_hash
        and unit.read_bytes() == original,
        "Service changed during preparation",
    )
    stopped = False
    try:
        stage_binary(candidate, new)
        write_atomic(
            journal, json.dumps({"to": commit, "schema": version, "phase": "legacy-prepared"}).encode()
        )
        require(state_check(state) == version and legacy_pid(active) == pid, "RC changed during preparation")
        stopped = True
        service("stop")
        require(state_check(state) == version, "RC state changed before switch")
        snapshot = backup(root, new, version)
        require(
            file_hash(root / "config/central.toml") == config_hash and prop(FRPC, "MainPID") == frpc,
            "Configuration or FRPC changed during switch",
        )
        checkpoint = root / "state/release-checkpoints" / ("binary-migration-" + commit[:12])
        checkpoint.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_atomic(checkpoint / "previous-service-unit", original)
        write_atomic(checkpoint / "backup-path", (str(snapshot) + "\n").encode())
        write_atomic(
            journal,
            json.dumps(
                {"to": commit, "schema": version, "phase": "legacy-switching", "checkpoint": checkpoint.name}
            ).encode(),
        )
        os.replace(new, binary)
        sync_dir(root)
        write_atomic(unit, replacement)
        run("systemctl", "--user", "daemon-reload", timeout=30)
        service("start")
        wait_ready(root, binary, frpc, config_hash)
        require(state_check(state, require_idle=False) == version, "Unexpected database schema")
        # Retain the fixed root-owned launcher and narrow delegated authorization.
        write_atomic(publisher, Path(__file__).read_bytes(), 0o700)
    except BaseException:
        if stopped:
            service("stop")
            require(
                state_check(state, require_idle=False) == version,
                "Database schema changed; manual recovery required",
            )
            write_atomic(unit, original)
            write_atomic(publisher, old_publisher, 0o700)
            run("systemctl", "--user", "daemon-reload", timeout=30)
            service("start")
            time.sleep(4)
            verify_legacy(root, active, publisher, frpc, config_hash)
        binary.unlink(missing_ok=True)
        new.unlink(missing_ok=True)
        journal.unlink(missing_ok=True)
        sync_dir(root)
        raise
    write_atomic(journal, json.dumps({"to": commit, "schema": version, "phase": "legacy-verified"}).encode())
    print(f"Verified backup {snapshot.name}; migrated to fixed binary", flush=True)


def migrate(root, repository, commit, frpc, config_hash, caller):
    require(
        run("git", "-C", str(repository), "show", f"{commit}:scripts/publish-central.py", capture=True)
        == Path(__file__).read_text().strip(),
        "Migration publisher differs from the trusted committed source",
    )
    active = legacy_release(root)
    pid = legacy_pid(active)
    publisher = root / "bin/publish-central.py"
    require(publisher.is_file() and not publisher.is_symlink(), "Missing installed source publisher")
    unit = Path(prop(RC, "FragmentPath"))
    require(
        unit.is_file()
        and not unit.is_symlink()
        and unit.stat().st_uid == os.geteuid()
        and not prop(RC, "DropInPaths"),
        "Unexpected managed service unit or override",
    )
    migrated_unit(root, unit.read_bytes())
    previous = (active / "frontend/.frontend-release").read_text().strip()
    backend = (active / ".ready").read_text().strip()
    require(
        SHA.fullmatch(previous) and SHA.fullmatch(backend) and previous != commit,
        "Invalid legacy release provenance",
    )
    changed(repository, previous, commit)
    changed(repository, backend, commit)
    verify_legacy(root, active, publisher, frpc, config_hash)
    state_check(root / "state/central")
    # Validate historical directory names without modifying any existing data.
    legacy_directories(root)
    record_publish(root, caller, commit, "migration", "started")
    result = "failed"
    try:
        with tempfile.TemporaryDirectory(prefix=".publish-build-", dir=root) as work:
            candidate = build_candidate(Path(work), repository, commit, active / "frontend/dist", previous)
            local_source(root, expected=(repository, commit))
            migrate_switch(root, active, candidate, commit, frpc, config_hash, pid, unit, publisher)
        # The old build trees are removed only after the new fixed binary is verified.
        # Private state, credentials, backups and historical audit records are outside these trees.
        paths = legacy_directories(root)
        require(legacy_release(root) == active, "Legacy pointer changed after migration")
        verify(root, root / "codex-rc", frpc, config_hash)
        (root / "current").unlink()
        for path in paths:
            shutil.rmtree(path)
        (root / "publish-transaction.json").unlink()
        sync_dir(root)
        result = "published"
        print(f"PASS migrated {commit[:12]} (binary); previous build trees removed", flush=True)
    finally:
        record_publish(root, caller, commit, "migration", result)


def artifact_binding(root, caller):
    directory = root / "config/binary-publishers"
    if directory.exists() or directory.is_symlink():
        require(
            directory.is_dir()
            and not directory.is_symlink()
            and directory.stat().st_uid == os.geteuid()
            and not directory.stat().st_mode & 0o077,
            "Unsafe publisher directory",
        )
        require(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,63}", caller), "Invalid publisher")
        binding, key = directory / (caller + ".source"), directory / (caller + ".pem")
    else:
        binding, key = root / "config/binary-source", root / "config/release-public.pem"
        if not binding.exists() and not binding.is_symlink():
            return None
    require(
        binding.is_file()
        and not binding.is_symlink()
        and binding.stat().st_uid == os.geteuid()
        and not binding.stat().st_mode & 0o077,
        "Missing or unsafe publisher binding",
    )
    source = Path(binding.read_text().strip())
    require(source.is_absolute(), "Expected absolute artifact directory")
    return source, key


def publish_artifact(root, source, key, caller, frpc, config_hash, *, check_only=False, expected=None):
    binary = root / "codex-rc"
    pid = runtime_pid(root, binary)
    current = package_info(binary)
    if check_only:
        verify(root, binary, frpc, config_hash, pid)
        print(f"PASS managed binary {current['commit'][:12]} (artifact mode)", flush=True)
        return
    release = runpy.run_path(str(Path(__file__).with_name("binary-release.py")))
    with tempfile.TemporaryDirectory(prefix=".verified-", dir=root) as tmp:
        candidate, commit = release["prepare"](source, Path(tmp), key, current, package_info, expected)
        record_publish(root, caller, commit, "artifact", "started")
        try:
            publish_binary(root, candidate, commit, frpc, config_hash, pid)
        except BaseException:
            record_publish(root, caller, commit, "artifact", "failed")
            raise
        record_publish(root, caller, commit, "artifact", "published")
        print(f"PASS published {commit[:12]} (artifact)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check the configured local main and running service without switching",
    )
    parser.add_argument(
        "--migrate", action="store_true", help="Owner-only one-time migration of managed source deployment"
    )
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(
        os.geteuid() != 0 and root.stat().st_uid == os.geteuid() and root.stat().st_mode & 0o077 == 0,
        "Run as the private deployment owner, never root",
    )
    os.umask(0o077)
    os.chdir(root)
    owner = pwd.getpwuid(os.geteuid())
    caller = os.environ.get("SUDO_USER", owner.pw_name)
    require(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,63}", caller), "Invalid publisher identity")
    require(
        not args.migrate or (caller == owner.pw_name and not args.check),
        "Migration requires the direct deployment owner",
    )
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
        GIT_ALLOW_PROTOCOL="file",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        PIP_CONFIG_FILE=os.devnull,
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        CI="true",
    )
    with release_lock(root):
        assert_no_transaction(root)
        frpc = prop(FRPC, "MainPID")
        require(
            frpc.isdecimal() and int(frpc) > 0 and prop(FRPC, "ActiveState") == "active",
            "FRPC is not running",
        )
        config_path = root / "config/central.toml"
        profile = tomllib.loads(config_path.read_text())
        require(
            Path(profile.get("config_dir", "")).expanduser().resolve() == root / "state/central",
            "Unexpected state directory in managed deployment",
        )
        config_hash = file_hash(config_path)
        artifact = None if args.migrate else artifact_binding(root, caller)
        if artifact:
            source, key = artifact
            publish_artifact(
                root,
                source,
                key,
                caller,
                frpc,
                config_hash,
                check_only=args.check,
            )
            return
        repository, commit = local_source(root)
        if args.migrate:
            migrate(root, repository, commit, frpc, config_hash, caller)
            return
        binary = root / "codex-rc"
        info = package_info(binary)
        pid = runtime_pid(root, binary)
        dirty = changed(repository, info["commit"], commit)
        kind = "binary" if dirty else "unchanged"
        print(f"Publisher {caller}: local main {commit[:12]}, plan {kind}", flush=True)
        result = "failed"
        record_publish(root, caller, commit, kind, "started")
        try:
            if args.check or not dirty:
                verify(root, binary, frpc, config_hash, pid)
                result = "checked" if args.check else "unchanged"
                return
            with tempfile.TemporaryDirectory(prefix=".publish-build-", dir=root) as work:
                build = Path(work)
                previous = build / "previous-assets"
                run(str(binary), "--export-public-assets", str(previous), timeout=70)
                candidate = build_candidate(build, repository, commit, previous, info["commit"])
                local_source(root, expected=(repository, commit))
                publish_binary(root, candidate, commit, frpc, config_hash, pid)
            result = "published"
            print(f"PASS published {commit[:12]} (binary)", flush=True)
        finally:
            record_publish(root, caller, commit, kind, result)


if __name__ == "__main__":

    def interrupted(_signum, _frame):
        raise InterruptedError("Release interrupted")

    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        sqlite3.Error,
        KeyError,
        TypeError,
    ) as error:
        print(f"Release failed: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(1)
