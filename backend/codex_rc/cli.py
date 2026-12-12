"""Local management of the Codex RC service, never the Codex or FRP daemon."""

from __future__ import annotations

import argparse
import getpass
import os
import sqlite3
import ssl
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import build_opener, HTTPSHandler, ProxyHandler

from . import __version__

UNIT = "codex-rc.service"


def unit_name(mode="central"):
    if mode != "central":
        raise ValueError("Only Central deployment is supported.")
    return UNIT


def mode_config(mode="central"):
    from .mode import resolve_mode
    from .central.config import CentralConfig

    resolve_mode(mode)
    return CentralConfig.from_env()


def probe(endpoint="live", mode="central", cfg=None) -> bool:
    try:
        cfg = cfg or mode_config(mode)
        ctx = ssl.create_default_context(cafile=str(cfg.tls_cert))
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ctx))
        with opener.open(f"https://127.0.0.1:{cfg.port}/api/v2/health/{endpoint}", timeout=3) as response:
            return response.status == 200
    except (OSError, ValueError, URLError):
        return False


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
        if args.upgrade_schema and args.dry_run:
            from .platform import temporary_state_directory

            with temporary_state_directory("codex-rc-check-upgrade-") as state:
                stage_restore(args.backup_dir, state / "staged", args.recovery_key, upgrade_schema=True)
            print("Offline upgrade rehearsed in a disposable private copy. No state was activated.")
            return
        if args.action == "verify-backup" or args.dry_run:
            print(
                "Isolated restoration verified; source schema",
                verify_backup(args.backup_dir, args.recovery_key),
            )
            return
        if args.restore_dir is None:
            raise ValueError("--restore-dir is required and must not exist.")
        stage_restore(
            args.backup_dir, args.restore_dir, args.recovery_key, upgrade_schema=args.upgrade_schema
        )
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
        description="Maintain Codex RC state; deploy the Linux binary via the systemd template.",
        epilog="Foreground: codex-rc -c config.toml / codex-rc serve -c config.toml --check.",
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=[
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
    parser.add_argument(
        "--upgrade-schema",
        action="store_true",
        help="Upgrade only a verified stage-restore copy. The restored data remains isolated.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.upgrade_schema and args.action != "stage-restore":
        parser.error("--upgrade-schema is only valid with stage-restore.")
    if args.action is None:
        if args.config is None and args.data_dir is None and not args.check:
            parser.error("Specify a management action, configuration file (-c), or state directory.")
        from .__main__ import main as serve_main

        serve_main(argv)
        return 0
    is_backup = args.action in ("backup", "verify-backup", "stage-restore")
    if args.check or (
        not is_backup and args.action != "doctor" and (args.config is not None or args.data_dir is not None)
    ):
        parser.error("Use --check for startup, and -c/--data-dir for startup or backup commands.")
    try:
        mode = args.mode or "central"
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
            from .config_file import configuration_environment

            with configuration_environment(args.config, mode, data_dir=args.data_dir):
                return doctor(mode)
        raise ValueError("Unknown maintenance action")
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
