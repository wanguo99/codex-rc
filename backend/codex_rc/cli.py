"""Local management of the Codex RC service, never the Codex or FRP daemon."""

from __future__ import annotations

import argparse
import getpass
import stat
from contextlib import closing
import io
import os
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import build_opener, HTTPSHandler, ProxyHandler

from . import __version__

UNIT = "codex-rc.service"


def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def systemctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check)


def active() -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", UNIT], check=False).returncode == 0


def root_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))).expanduser() / "codex-rc"


def quote(value: Path | str) -> str:
    return '"' + str(value).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"') + '"'


def unit_text(root: Path, release: Path | None = None) -> str:
    current = release or root / "current"
    # WorkingDirectory is a scalar systemd path, unlike the argument list in ExecStart.
    # Quoting it makes systemd treat the quote as part of the path.
    if not current.is_absolute() or any(char in str(current) for char in "\n\r\x00"):
        raise ValueError("Release directory must be an absolute, single-line path.")
    working_directory = str(current).replace("%", "%%")
    return f"""[Unit]
Description=Codex RC remote session companion
After=network-online.target

[Service]
Type=simple
WorkingDirectory={working_directory}
Environment={quote("PYTHONPATH=" + str(current / "backend"))}
EnvironmentFile=-%h/.config/codex-rc/service.env
ExecStart={quote(current / ".venv/bin/python")} -m codex_rc --mode local
Restart=on-failure
RestartSec=3
TimeoutStopSec=15
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=default.target
"""


def verify_unit(text: str) -> None:
    if not shutil.which("systemd-analyze"):
        return
    with tempfile.TemporaryDirectory(prefix="codex-rc-unit-") as directory:
        unit = Path(directory) / UNIT
        unit.write_text(text)
        run(["systemd-analyze", "--user", "verify", str(unit)])


def switch(root: Path, release: Path):
    if not (release / ".ready").is_file() or release.parent.resolve() != (root / "releases").resolve():
        raise ValueError("Release is not ready or outside the release directory.")
    current = root / "current"
    previous = root / "previous"
    if current.exists() and not current.is_symlink():
        raise ValueError("Refusing to overwrite a non-managed current directory.")
    if previous.exists() and not previous.is_symlink():
        raise ValueError("Refusing to overwrite a non-managed previous directory.")
    old = current.resolve() if current.exists() else None
    if old == release.resolve():
        return old
    if old and old.parent.resolve() == (root / "releases").resolve():
        atomic_link(previous, old)
    atomic_link(current, release.resolve())
    return old


def atomic_link(path: Path, target: Path):
    temp = path.with_name(path.name + ".new")
    if temp.exists() or temp.is_symlink():
        if not temp.is_symlink():
            raise ValueError("Unexpected temporary release path.")
        temp.unlink()
    temp.symlink_to(target, target_is_directory=True)
    os.replace(temp, path)


def probe(endpoint="live") -> bool:
    try:
        from .config import Config

        cfg = Config.from_env()
        ctx = ssl.create_default_context(cafile=str(cfg.tls_cert))
        if cfg.auth_mode == "ssh":
            import httpx

            try:
                with httpx.Client(
                    transport=httpx.HTTPTransport(uds=str(cfg.ssh_web_socket), verify=ctx),
                    trust_env=False,
                    timeout=3,
                ) as client:
                    return (
                        client.get(f"https://localhost:{cfg.port}/api/v1/health/{endpoint}").status_code
                        == 200
                    )
            except httpx.HTTPError:
                return False
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ctx))
        with opener.open(f"https://127.0.0.1:{cfg.port}/api/v1/health/{endpoint}", timeout=3) as response:
            return response.status == 200
    except (OSError, ValueError, URLError):
        return False


def wait_live(seconds=20):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if probe():
            return True
        time.sleep(0.5)
    return False


def backup_database():
    private = Path(os.environ.get("CODEX_RC_CONFIG_DIR", Path.home() / ".config/codex-rc")).expanduser()
    src = private / "remember-sessions.sqlite3"
    if not src.is_file():
        return
    if src.is_symlink() or src.stat().st_mode & 0o077:
        raise ValueError("Database is not a private regular file.")
    backups = private / "backups"
    backups.mkdir(mode=0o700, exist_ok=True)
    dest = backups / ("state-" + str(time.time_ns()) + ".sqlite3")
    fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(src)) as source, closing(sqlite3.connect(dest)) as target:
        source.backup(target)
    for old in sorted(backups.glob("state-*.sqlite3"), reverse=True)[5:]:
        if old.is_file() and not old.is_symlink():
            old.unlink()


def install(source: Path, dry_run=False, build_only=False):
    source = source.resolve()
    root = root_path().resolve()
    commit = run(
        ["git", "-C", str(source), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    if run(
        ["git", "-C", str(source), "status", "--porcelain", "--untracked-files=no"],
        capture_output=True,
        text=True,
    ).stdout.strip():
        raise ValueError("Commit tracked source changes before deploying a reproducible release.")
    release = root / "releases" / commit[:12]
    if dry_run:
        print(
            "Plan: build committed release",
            commit[:12],
            ", then atomically update the Codex RC user service. No changes made.",
        )
        return
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    (root / "releases").mkdir(mode=0o700, exist_ok=True)
    if not (release / ".ready").is_file():
        if release.exists():
            raise ValueError("An incomplete release exists; inspect it before retrying.")
        release.mkdir(mode=0o700)
        try:
            archive = run(["git", "-C", str(source), "archive", "HEAD"], capture_output=True).stdout
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
                for entry in tar.getmembers():
                    if not entry.isfile() and not entry.isdir():
                        raise ValueError("Unsupported archived file type.")
                    if Path(entry.name).is_absolute() or ".." in Path(entry.name).parts:
                        raise ValueError("Invalid archived path.")
                tar.extractall(release, filter="data")
            run([sys.executable, "-m", "venv", str(release / ".venv")])
            python = release / ".venv/bin/python"
            run([str(python), "-m", "pip", "install", "-r", str(release / "requirements.lock")])
            run([str(python), "-m", "pip", "check"])
            run(["npm", "--prefix", str(release / "frontend"), "ci"])
            run(["npm", "--prefix", str(release / "frontend"), "run", "build"])
            run(
                [str(python), "-B", "-m", "unittest", "discover", "-s", "tests", "-q"],
                cwd=release,
                env=os.environ | {"PYTHONPATH": str(release / "backend")},
            )
            shutil.rmtree(release / "frontend/node_modules")
            (release / ".ready").write_text(commit + "\n")
        except BaseException:
            shutil.rmtree(release)
            raise
    if build_only:
        verify_unit(unit_text(root, release))
        print("Verified build of release", commit[:12], "without service registration or activation.")
        return
    unit_dir = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd/user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit = unit_dir / UNIT
    if unit.exists() and "Codex RC remote session companion" not in unit.read_text():
        raise ValueError("A different service uses this unit name.")
    # Validate the scalar paths and executable before changing the active release pointer.
    verify_unit(unit_text(root, release))
    was_active = active()
    backup_database()
    old = switch(root, release)
    tmp = unit.with_suffix(".service.new")
    tmp.write_text(unit_text(root))
    os.replace(tmp, unit)
    systemctl("daemon-reload")
    systemctl("enable", UNIT)
    if was_active:
        systemctl("restart", UNIT)
        if not wait_live():
            if old:
                switch(root, old)
                systemctl("restart", UNIT)
            raise RuntimeError("New service did not become live; previous release restored where available.")
    bin_dir = Path.home() / ".local/bin"
    bin_dir.mkdir(exist_ok=True, parents=True)
    command = bin_dir / "codex-rc"
    target = root / "current/scripts/codex-rc"
    if not command.exists() and not command.is_symlink():
        command.symlink_to(target)
    print(
        "Installed release",
        commit[:12],
        ". Start explicitly with codex-rc start; existing development/FRP/Codex services are not stopped.",
    )


def managed_unit() -> Path:
    unit = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd/user" / UNIT
    if not unit.is_file() or "Codex RC remote session companion" not in unit.read_text():
        raise ValueError("No managed Codex RC user service; use the installer first.")
    return unit


def doctor():
    print("Codex RC", __version__)
    try:
        from .config import Config

        cfg = Config.from_env()
        print("Private configuration: valid")
        print(
            "Codex socket:",
            "present"
            if cfg.socket.exists() and stat.S_ISSOCK(cfg.socket.stat().st_mode)
            else "missing or invalid",
        )
        print("Frontend:", "built" if (cfg.frontend / "index.html").is_file() else "missing")
        try:
            info = ssl._ssl._test_decode_cert(str(cfg.tls_cert))
            remaining = int((ssl.cert_time_to_seconds(info["notAfter"]) - time.time()) / 86400)
            print("TLS certificate:", f"{remaining} days remaining")
        except (ValueError, OSError, KeyError):
            print("TLS certificate: unreadable")
        print("Web service:", "live" if probe() else "unavailable")
        print("Codex connectivity:", "ready" if probe("ready") else "not ready")
        print("Background push:", "configured" if cfg.push_contact else "disabled")
        print("Configured workspaces:", len(cfg.workspaces))
        print(
            "Authentication:",
            {
                "ssh": "SSH-only private Unix transport",
                "password": "Local Web account",
                "token": "Legacy RC access token",
            }[cfg.auth_mode],
        )
    except (ValueError, OSError) as exc:
        print("Configuration requires attention:", type(exc).__name__)
        return 1
    return 0


def set_local_account() -> int:
    from .local_account import local_account_file, write_local_account

    if not sys.stdin.isatty():
        raise ValueError("Local account configuration requires an interactive terminal.")
    username = input("Local Web username [admin]: ").strip() or "admin"
    password = getpass.getpass("Initial password [admin]: ") or "admin"
    if (getpass.getpass("Confirm initial password [admin]: ") or "admin") != password:
        raise ValueError("Passwords do not match.")
    write_local_account(local_account_file(), username, password, initial=True)
    print("Local Web account configured. Restart Codex RC to apply the new credentials.")
    return 0


def init_central() -> int:
    from .passwords import initial_password_hash, normalize_username
    from .central.config import central_directory, initialize_private_directory
    from .central.repository import CentralRepository

    if not sys.stdin.isatty():
        raise ValueError("Central administrator initialization requires an interactive terminal.")
    directory = central_directory()
    initialize_private_directory(directory)
    repo = CentralRepository(directory / "central.sqlite3")
    if repo.has_admin():
        raise ValueError("Central administrator already exists.")
    username = normalize_username(input("RC administrator username [admin]: ").strip() or "admin")
    password = getpass.getpass("Initial password [admin]: ") or "admin"
    if (getpass.getpass("Confirm initial password [admin]: ") or "admin") != password:
        raise ValueError("Passwords do not match.")
    repo.bootstrap_admin(username, initial_password_hash(username, password), must_change_password=True)
    print("Central account initialized. Configure trusted HTTPS and start with --mode central.")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    provisioning = ("approve-target", "revoke-target", "init-vault")
    if argv and argv[0] in provisioning:
        from .central.provision import provision

        try:
            return provision(argv)
        except (OSError, ValueError, sqlite3.Error) as exc:
            print(str(exc) if isinstance(exc, ValueError) else type(exc).__name__, file=sys.stderr)
            return 1
    parser = argparse.ArgumentParser(prog="codex-rc", description="Manage only the Codex RC user service.")
    parser.add_argument(
        "action",
        choices=[
            "install",
            "update",
            "rollback",
            "start",
            "stop",
            "restart",
            "status",
            "doctor",
            "version",
            "uninstall",
            "init-central",
            "set-local-account",
            *provisioning,
        ],
    )
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--build-only", action="store_true", help="Build and test only; do not register a service."
    )
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "set-local-account":
            return set_local_account()
        if args.action == "init-central":
            return init_central()
        if args.action == "version":
            print(__version__)
            return 0
        if args.action == "doctor":
            return doctor()
        if args.action in ("install", "update"):
            install(args.source, args.dry_run, args.build_only)
            return 0
        if args.action == "rollback":
            root = root_path()
            previous = root / "previous"
            if not previous.is_symlink():
                raise ValueError("No previous release is installed.")
            if args.dry_run:
                print("Would restore previous release.")
                return 0
            backup_database()
            old = switch(root, previous.resolve())
            if active():
                systemctl("restart", UNIT)
                if not wait_live():
                    if old:
                        switch(root, old)
                        systemctl("restart", UNIT)
                    raise RuntimeError("Rollback did not become live.")
            return 0
        if args.action == "uninstall":
            if not args.yes:
                raise ValueError(
                    "Use --yes to remove the Codex RC service registration; private data is preserved."
                )
            unit = (
                Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd/user" / UNIT
            )
            if not unit.is_file() or "Codex RC remote session companion" not in unit.read_text():
                raise ValueError("No managed service registration.")
            systemctl("disable", "--now", UNIT)
            unit.unlink()
            systemctl("daemon-reload")
            return 0
        managed_unit()
        if args.action == "start" and not active() and os.environ.get("CODEX_RC_AUTH_MODE", "token") != "ssh":
            with socket.socket() as sock:
                sock.settimeout(0.3)
                if sock.connect_ex(("127.0.0.1", 6201)) == 0:
                    raise ValueError(
                        "Port 6201 is already in use. Stop only the intended service before starting."
                    )
        return systemctl(args.action, UNIT, check=False).returncode
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(
            str(exc)
            if isinstance(exc, (ValueError, RuntimeError))
            else f"Operation failed: {type(exc).__name__}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
