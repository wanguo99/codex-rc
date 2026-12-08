"""Local management of the Codex RC service, never the Codex or FRP daemon."""

from __future__ import annotations

import argparse
import getpass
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


def unit_name(mode="central"):
    if mode != "central":
        raise ValueError("Only Central deployment is supported.")
    return "codex-rc-central.service"


def mode_config(mode="central"):
    from .mode import resolve_mode
    from .central.config import CentralConfig

    resolve_mode(mode)
    return CentralConfig.from_env()


def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def systemctl(*args, check=True):
    return subprocess.run(["systemctl", "--user", *args], check=check)


def active(mode="central") -> bool:
    return (
        subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", unit_name(mode)], check=False
        ).returncode
        == 0
    )


def root_path(mode="central") -> Path:
    name = unit_name(mode).removesuffix(".service")
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))).expanduser() / name


def quote(value: Path | str) -> str:
    return '"' + str(value).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"') + '"'


def unit_text(root: Path, release: Path | None = None, mode="central") -> str:
    current = release or root / "current"
    # WorkingDirectory is a scalar systemd path, unlike the argument list in ExecStart.
    # Quoting it makes systemd treat the quote as part of the path.
    if not current.is_absolute() or any(char in str(current) for char in "\n\r\x00"):
        raise ValueError("Release directory must be an absolute, single-line path.")
    working_directory = str(current).replace("%", "%%")
    unit_name(mode)
    environment = (
        "Environment=CODEX_RC_MODE=central\nEnvironmentFile=-%h/.config/codex-rc/central/service.env\n"
    )
    return f"""[Unit]
Description=Codex RC remote session companion
After=network-online.target

[Service]
Type=simple
WorkingDirectory={working_directory}
Environment={quote("PYTHONPATH=" + str(current / "backend"))}
{environment}ExecStart={quote(current / ".venv/bin/python")} -m codex_rc --mode central
Restart=on-failure
RestartSec=3
TimeoutStopSec=15
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=default.target
"""


def verify_unit(text: str, mode="central") -> None:
    if not shutil.which("systemd-analyze"):
        return
    with tempfile.TemporaryDirectory(prefix="codex-rc-unit-") as directory:
        unit = Path(directory) / unit_name(mode)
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


def probe(endpoint="live", mode="central", cfg=None) -> bool:
    try:
        cfg = cfg or mode_config(mode)
        ctx = ssl.create_default_context(cafile=str(cfg.tls_cert))
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ctx))
        with opener.open(f"https://127.0.0.1:{cfg.port}/api/v2/health/{endpoint}", timeout=3) as response:
            return response.status == 200
    except (OSError, ValueError, URLError):
        return False


def wait_live(seconds=20, mode="central"):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if probe("ready", mode=mode):
            return True
        time.sleep(0.5)
    return False


def activate_release(root, release, mode, running):
    current = root / "current"
    previous = root / "previous"
    rollback_point = previous.readlink() if previous.is_symlink() else None
    old = switch(root, release)
    if not running:
        return
    try:
        systemctl("restart", unit_name(mode))
        if not wait_live(mode=mode):
            raise RuntimeError("Service failed the release health check.")
    except (OSError, subprocess.CalledProcessError, RuntimeError):
        if old is None:
            raise
        atomic_link(current, old)
        if rollback_point is None:
            previous.unlink(missing_ok=True)
        else:
            atomic_link(previous, rollback_point)
        systemctl("restart", unit_name(mode))
        if not wait_live(mode=mode):
            raise RuntimeError("Restored release also failed the health check.") from None
        raise RuntimeError(
            "Release health check failed; restored and verified the previous service."
        ) from None


def backup_database(mode="central", *, output=None, recovery_key=None):
    unit_name(mode)
    from .central.backup import backup_central

    return backup_central()


def install(source: Path, dry_run=False, build_only=False, mode="central"):
    source = source.resolve()
    root = root_path(mode).resolve()
    unit_id = unit_name(mode)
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
            f", then atomically update the {mode} Codex RC user service. No changes made.",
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
        verify_unit(unit_text(root, release, mode), mode)
        print("Verified build of release", commit[:12], "without service registration or activation.")
        return
    # Stage public immutable assets before registering or switching the service.
    # Existing browser tabs may still request a lazy chunk from the prior shell.
    current = root / "current"
    if current.is_symlink():
        old = current.resolve(strict=True)
        if old.parent != (root / "releases").resolve():
            raise ValueError("Current release is outside the release directory.")
        if old != release.resolve():
            helper = Path(__file__).resolve().parents[2] / "frontend/scripts/retain-assets.mjs"
            run(
                [
                    "node",
                    str(helper),
                    str(old / "frontend/dist"),
                    str(release / "frontend/dist"),
                    "--apply",
                ]
            )
    elif current.exists():
        raise ValueError("Refusing to overwrite a non-managed current directory.")
    unit_dir = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd/user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit = unit_dir / unit_id
    if unit.exists() and "Codex RC remote session companion" not in unit.read_text():
        raise ValueError("A different service uses this unit name.")
    # Validate the scalar paths and executable before changing the active release pointer.
    verify_unit(unit_text(root, release, mode), mode)
    was_active = active(mode)
    # A first install only registers the selected mode; it cannot create or
    # overwrite existing central configuration or silently initialize a key.
    from .central.config import central_directory

    if (central_directory() / "central.sqlite3").exists():
        backup_database(mode)
    tmp = unit.with_suffix(".service.new")
    tmp.write_text(unit_text(root, mode=mode))
    os.replace(tmp, unit)
    systemctl("daemon-reload")
    systemctl("enable", unit_id)
    activate_release(root, release, mode, was_active)
    bin_dir = Path.home() / ".local/bin"
    bin_dir.mkdir(exist_ok=True, parents=True)
    command = bin_dir / "codex-rc"
    target = root / "current/scripts/codex-rc"
    if not command.exists() and not command.is_symlink():
        command.symlink_to(target)
    print(
        "Installed release",
        commit[:12],
        f". Start explicitly with codex-rc start --mode {mode}; existing development/FRP/Codex services are not stopped.",
    )


def managed_unit(mode="central") -> Path:
    unit = (
        Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
        / "systemd/user"
        / unit_name(mode)
    )
    if not unit.is_file() or "Codex RC remote session companion" not in unit.read_text():
        raise ValueError("No managed Codex RC user service; use the installer first.")
    return unit


def doctor(mode="central"):
    unit_name(mode)
    from .central.backup import inspect_database, verify_vault_key
    from .central.config import central_directory

    try:
        cfg = mode_config(mode)
        version, vault = inspect_database(cfg.database.absolute())
        if vault:
            verify_vault_key(cfg.database, central_directory())
        # Loading a TLS context verifies the certificate/private key pair.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cfg.tls_cert, cfg.tls_key)
        cert_info = ssl._ssl._test_decode_cert(str(cfg.tls_cert))
        if (
            not ssl.cert_time_to_seconds(cert_info["notBefore"])
            <= time.time()
            < ssl.cert_time_to_seconds(cert_info["notAfter"])
        ):
            raise ValueError("TLS certificate is not currently valid.")
        print("Private configuration and TLS: valid")
        print("Database: schema", version)
        print("Vault:", "key available" if vault else "not initialized")
        print("Frontend:", "built" if (cfg.frontend / "index.html").is_file() else "missing")
        print("Web service:", "live" if probe(mode=mode) else "unavailable")
        print("Central readiness:", "ready" if probe("ready", mode=mode) else "not ready")
        print("Background push:", "configured" if cfg.push_contact else "disabled")
        return 0
    except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
        print("Configuration requires attention:", type(exc).__name__)
        return 1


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
    policy = os.environ.get("CODEX_RC_INITIAL_PASSWORD_POLICY", "manual")
    if policy not in {"manual", "random"}:
        raise ValueError("Invalid Central initial password policy.")
    if policy == "random":
        import secrets

        if not sys.stdout.isatty():
            raise ValueError("Random administrator credentials require interactive terminal output.")
        password = secrets.token_urlsafe(24)
    else:
        password = getpass.getpass("Initial password [admin]: ") or "admin"
        if (getpass.getpass("Confirm initial password [admin]: ") or "admin") != password:
            raise ValueError("Passwords do not match.")
    repo.bootstrap_admin(username, initial_password_hash(username, password), must_change_password=True)
    if policy == "random":
        print("Initial administrator password (shown once):", password)
    print("Central account initialized. Configure trusted HTTPS and start with --mode central.")
    return 0


def maintain_backup(args):
    from .central.backup import backup_central, stage_restore, verify_backup
    from .config_file import configuration_environment

    with configuration_environment(args.config, args.mode, data_dir=args.data_dir):
        if args.action == "backup":
            if args.dry_run:
                print("Would create an encrypted private central backup; no changes made.")
            else:
                print("Private backup verified:", backup_central().name)
            return
        if args.backup_dir is None:
            raise ValueError("--backup-dir is required.")
        if args.action == "verify-backup" or args.dry_run:
            print(
                "Isolated restoration verified; source schema",
                verify_backup(args.backup_dir, args.recovery_key),
            )
            return
        if args.restore_dir is None:
            raise ValueError("--restore-dir is required and must not exist.")
        stage_restore(args.backup_dir, args.restore_dir, args.recovery_key)
        print("Private recovery directory prepared. No service or target was activated.")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # The foreground runner has a separate parser to avoid mixing service
    # management flags with startup configuration. Keep existing verbs intact.
    if argv and argv[0] == "monitor":
        from .monitor import monitor_cli

        return monitor_cli(argv[1:])
    if argv and argv[0] == "serve":
        from .__main__ import main as serve_main

        serve_main(argv[1:])
        return 0
    if argv and argv[0] in {"rotate-vault", "rotate-web-sessions", "key-status"}:
        if argv[0] == "rotate-vault":
            from .central.vault_rotation import rotation_cli
        elif argv[0] == "key-status":
            from .central.vault_rotation import key_status_cli as rotation_cli
        else:
            from .central.session_keys import rotation_cli

        try:
            return rotation_cli(argv[1:])
        except (ValueError, OSError, sqlite3.Error) as exc:
            print(str(exc) if isinstance(exc, ValueError) else "Private vault unavailable.", file=sys.stderr)
            return 1
    if argv and argv[0] == "reconcile-restore":
        from .recovery import recovery_cli

        try:
            return recovery_cli(argv[1:])
        except (ValueError, OSError, sqlite3.Error) as exc:
            print(str(exc) if isinstance(exc, ValueError) else "Recovery state unavailable.", file=sys.stderr)
            return 1
    if argv and argv[0] == "export-audit":
        from .audit import audit_cli

        try:
            return audit_cli(argv[1:])
        except (ValueError, OSError, sqlite3.Error) as exc:
            print(
                str(exc) if isinstance(exc, ValueError) else "Private audit store unavailable.",
                file=sys.stderr,
            )
            return 1
    provisioning = (
        "transfer-platform-admin",
        "recover-platform-admin",
        "approve-target",
        "revoke-target",
        "init-vault",
        "check-socket-owners",
        "activate-socket-owners",
    )
    if argv and argv[0] in provisioning:
        from .central.provision import provision

        try:
            return provision(argv)
        except (OSError, ValueError, sqlite3.Error) as exc:
            print(str(exc) if isinstance(exc, ValueError) else type(exc).__name__, file=sys.stderr)
            return 1
    parser = argparse.ArgumentParser(
        prog="codex-rc",
        description="Manage only the Codex RC user service.",
        epilog="Foreground: codex-rc -c config.toml / codex-rc serve -c config.toml --check.",
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=[
            "install",
            "update",
            "rollback",
            "start",
            "stop",
            "restart",
            "status",
            "doctor",
            "monitor",
            "backup",
            "verify-backup",
            "reconcile-restore",
            "export-audit",
            "key-status",
            "rotate-vault",
            "rotate-web-sessions",
            "stage-restore",
            "version",
            "uninstall",
            "init-central",
            *provisioning,
        ],
    )
    parser.add_argument("--mode", choices=("central",), default=None)
    parser.add_argument("-c", "--config", type=Path, help="TOML file for startup or backup commands.")
    parser.add_argument(
        "--data-dir", type=Path, help="Private state directory for startup or backup commands."
    )
    parser.add_argument("--check", action="store_true", help="Validate foreground configuration.")
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--recovery-key", type=Path)
    parser.add_argument("--restore-dir", type=Path)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--build-only", action="store_true", help="Build and test only; do not register a service."
    )
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    if args.action is None:
        if args.config is None and args.data_dir is None and not args.check:
            parser.error("Specify a management action, configuration file (-c), or state directory.")
        from .__main__ import main as serve_main

        serve_main(argv)
        return 0
    is_backup = args.action in ("backup", "verify-backup", "stage-restore")
    if args.check or (not is_backup and (args.config is not None or args.data_dir is not None)):
        parser.error("Use --check for startup, and -c/--data-dir for startup or backup commands.")
    try:
        mode = args.mode or "central"
        unit_id = unit_name(mode)
        if os.environ.get("CODEX_RC_MODE", mode) != mode and args.action not in {
            "version",
            "init-central",
        }:
            raise ValueError("CODEX_RC_MODE conflicts with --mode.")
        if is_backup:
            maintain_backup(args)
            return 0
        if args.action == "init-central":
            return init_central()
        if args.action == "version":
            print(__version__)
            return 0
        if args.action == "doctor":
            return doctor(mode)
        if args.action in ("install", "update"):
            install(args.source, args.dry_run, args.build_only, mode)
            return 0
        if args.action == "rollback":
            root = root_path(mode)
            previous = root / "previous"
            if not previous.is_symlink():
                raise ValueError("No previous release is installed.")
            if args.dry_run:
                print("Would restore previous release.")
                return 0
            backup_database(mode)
            activate_release(root, previous.resolve(), mode, active(mode))
            return 0
        if args.action == "uninstall":
            if not args.yes:
                raise ValueError(
                    "Use --yes to remove the Codex RC service registration; private data is preserved."
                )
            unit = (
                Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
                / "systemd/user"
                / unit_name(mode)
            )
            if not unit.is_file() or "Codex RC remote session companion" not in unit.read_text():
                raise ValueError("No managed service registration.")
            systemctl("disable", "--now", unit_id)
            unit.unlink()
            systemctl("daemon-reload")
            return 0
        managed_unit(mode)
        if args.action == "start" and not active(mode):
            # The service itself validates its EnvironmentFile and refuses any
            # bound port. Here check the default or explicitly exported port.
            port = int(os.environ.get("CODEX_RC_PORT", "6202"))
            if not 1024 <= port <= 65535:
                raise ValueError("Invalid unprivileged port.")
            with socket.socket() as sock:
                sock.settimeout(0.3)
                if sock.connect_ex(("127.0.0.1", port)) == 0:
                    raise ValueError(f"Port {port} is already in use; no service stopped.")
        return systemctl(args.action, unit_id, check=False).returncode
    except (ValueError, OSError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(
            str(exc)
            if isinstance(exc, (ValueError, RuntimeError))
            else f"Operation failed: {type(exc).__name__}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
