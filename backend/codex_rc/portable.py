"""Single-file Central startup with interactive, restartable initialization."""

import argparse
import asyncio
import hashlib
import ipaddress
import json
import os
import secrets
import shutil
import sqlite3
import sys
import subprocess
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from . import __version__
from .__main__ import check_tls, serve_bound
from .central.backup import verify_vault_key
from .central.config import CentralConfig, central_directory, listen_from_env, read_key
from .central.registry import TargetRegistry
from .central.repository import SCHEMA_VERSION, CentralRepository
from .central.vault import CredentialVault
from .central.web import create_central_app
from .config_file import configuration_environment
from .passwords import initial_password_hash
from .platform import host, write_new_private_file
from .recovery import require_released
from .static_assets import asset_tree_digest


_INITIALIZING = b"codex-rc-portable-v1\n"
MAINTENANCE = (
    "backup",
    "verify-backup",
    "stage-restore",
    "reconcile-restore",
    "key-status",
    "rotate-vault",
    "rotate-web-sessions",
    "recover-platform-admin",
    "transfer-platform-admin",
    "approve-target",
    "revoke-target",
    "init-vault",
    "check-socket-owners",
    "activate-socket-owners",
    "version",
    "monitor",
    "doctor",
    "export-audit",
)


def _prepare_tls(directory: Path):
    configured_cert = os.environ.get("CODEX_RC_TLS_CERT")
    configured_key = os.environ.get("CODEX_RC_TLS_KEY")
    if configured_cert or configured_key:
        if not (configured_cert and configured_key):
            raise ValueError("Configure both TLS paths for a custom certificate.")
        return
    if os.environ.get("CODEX_RC_LAN_HOST", "").strip():
        raise ValueError("An explicit TLS certificate and key are required for the LAN address.")
    key_path, certificate_path = directory / "tls.key", directory / "tls.crt"
    if certificate_path.exists():
        host.private_file(certificate_path)
        host.private_file(key_path)
        return
    if key_path.exists():
        with host.open_private_read(key_path) as stream:
            key = serialization.load_pem_private_key(stream.read(8192), password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise ValueError("Unexpected key in unfinished first run.")
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        write_new_private_file(
            key_path,
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
        )
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Codex RC localhost")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    write_new_private_file(certificate_path, cert.public_bytes(serialization.Encoding.PEM))


def _check_installed(config: CentralConfig):
    database = config.database
    require_released(database)
    with CentralRepository.inspect(database) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vault_metadata'"
        ).fetchone()
        has_vault = exists and db.execute("SELECT 1 FROM vault_metadata WHERE id=1").fetchone()
    if has_vault:
        verify_vault_key(database, database.parent)
    return config


def _print_initial_password(password):
    print("Initial password for admin (shown once):", password, flush=True)


def _prepare_instance(directory: Path, interactive: bool, *, initial_password=_print_initial_password):
    database, marker = directory / "central.sqlite3", directory / ".portable-init"
    if database.exists() and not marker.exists():
        return _check_installed(CentralConfig.from_env())
    if not interactive:
        raise ValueError("Run the first-time setup in an interactive terminal.")
    require_released(database)
    if marker.exists():
        with host.open_private_read(marker) as stream:
            if stream.read(len(_INITIALIZING) + 1) != _INITIALIZING:
                raise ValueError("Cannot verify the unfinished first run.")
    else:
        for item in directory.iterdir():
            if item.name not in {"central.toml", ".instance.lock"} and not item.name.startswith(
                (".portable-write-", ".private-write-")
            ):
                raise ValueError("The existing state directory requires explicit setup or recovery.")
        write_new_private_file(marker, _INITIALIZING)

    for name in ("session-key", "vault-key"):
        path = directory / name
        if not path.exists():
            if database.exists():
                raise ValueError("Restore the original private keys for the existing database.")
            write_new_private_file(path, secrets.token_bytes(32))
        read_key(path)
    _prepare_tls(directory)
    config = CentralConfig.from_env()
    check_tls(config, "central")
    repo = CentralRepository(database)
    with repo.db(write=True) as db:
        repo.upgrade(db, SCHEMA_VERSION)
    CredentialVault(TargetRegistry(repo), read_key(directory / "vault-key"))
    if repo.has_admin():
        print("Initial account already exists. Use offline administrator recovery if needed.", flush=True)
    else:
        password = secrets.token_urlsafe(24)
        repo.bootstrap_admin("admin", initial_password_hash("admin", password), must_change_password=True)
        initial_password(password)
    cert = x509.load_pem_x509_certificate(config.tls_cert.read_bytes())
    print("HTTPS certificate SHA-256:", cert.fingerprint(hashes.SHA256()).hex(), flush=True)
    marker.unlink()
    return config


@contextmanager
def prepared_service(*, interactive, initial_password=_print_initial_password):
    host.require_unprivileged()
    directory = central_directory()
    if not directory.exists() and not interactive:
        raise ValueError("Run the first-time setup in an interactive terminal.")
    host.ensure_private_directory(directory, parents=True, exist_ok=True)
    with host.lock_state_directories(directory):
        lan_host, port = listen_from_env()
        addresses = ("127.0.0.1", lan_host) if lan_host else ("127.0.0.1",)
        with host.bind_listeners(addresses, port, 128) as listeners:
            config = _prepare_instance(directory, interactive, initial_password=initial_password)
            yield config, listeners


def selected_profile(profile, data_dir):
    if profile is not None:
        return profile
    default_profile = (data_dir or central_directory()).expanduser() / "central.toml"
    return default_profile if default_profile.exists() else None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in MAINTENANCE:
        from .cli import main as maintenance

        return maintenance(argv)
    parser = argparse.ArgumentParser(
        prog="codex-rc", epilog="Maintenance subcommands: " + ", ".join(MAINTENANCE)
    )
    if argv[:1] == ["--install-github-update"]:
        if not getattr(sys, "frozen", False) or not sys.platform.startswith("linux"):
            parser.error("Requires a Linux release.")
        owner = argparse.ArgumentParser(prog="codex-rc --install-github-update")
        owner.add_argument("--channel", choices=("stable", "preview"), default="stable")
        owner.add_argument("--local-publisher")
        owner.add_argument("--admin", action="append", default=[])
        opts = owner.parse_args(argv[1:])
        root = Path(sys.executable).resolve().parent
        if root / "codex-rc" != Path(sys.executable).resolve():
            parser.error("Run from the managed codex-rc binary.")
        installer = Path(sys._MEIPASS) / "updater/install-github-update.py"
        env = os.environ.copy()
        env.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
        return subprocess.run(
            [
                "/usr/bin/python3",
                "-I",
                str(installer),
                "--root",
                str(root),
                "--channel",
                opts.channel,
                *([f"--local-publisher={opts.local_publisher}"] if opts.local_publisher else []),
                *[f"--admin={name}" for name in opts.admin],
            ],
            env=env,
        ).returncode
    parser.add_argument("-c", "--config", type=Path)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--package-info", action="store_true", help="Print built-in release verification data."
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--probe-service", action="store_true", help="Verify HTTPS and assets of this running release."
    )
    modes.add_argument(
        "--export-public-assets", type=Path, help="Export packaged public assets to a new directory."
    )
    args = parser.parse_args(argv)
    if args.export_public_assets is not None:
        if args.config or args.data_dir or args.check or args.package_info:
            parser.error("Public asset export is independent of service configuration.")
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle is None:
            parser.error("No portable package is running.")
        shutil.copytree(Path(bundle) / "web", args.export_public_assets)
        return 0
    if args.package_info:
        if args.config or args.data_dir or args.check or args.probe_service:
            parser.error("--package-info is independent of the service configuration.")
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle is None:
            parser.error("No portable package is running.")
        resources = Path(bundle)
        assets = resources / "web"
        manifest = assets / "portable-release.json"
        example = resources / "examples" / "central.toml"
        if not manifest.is_file() or not example.is_file():
            parser.error("This executable has no portable release manifest.")
        print(
            json.dumps(
                {
                    **json.loads(manifest.read_text(encoding="utf-8")),
                    "frontendSha256": asset_tree_digest(assets),
                    "exampleSha256": hashlib.sha256(example.read_bytes()).hexdigest(),
                    "sqliteVersion": sqlite3.sqlite_version,
                    "updateKeySha256": hashlib.sha256(
                        (resources / "updater/github-release.pub").read_bytes()
                    ).hexdigest(),
                    "schemaVersion": SCHEMA_VERSION,
                    "version": __version__,
                },
                sort_keys=True,
            )
        )
        return 0
    profile = selected_profile(args.config, args.data_dir)
    try:
        with configuration_environment(profile, "central", data_dir=args.data_dir):
            if args.probe_service:
                if args.check:
                    parser.error("Choose either --probe-service or --check.")
                from .release_journal import report_switch
                from .release_probe import verify_service

                asyncio.run(verify_service(CentralConfig.from_env()))
                report_switch()
                return 0
            if args.check:
                check_tls(CentralConfig.from_env(), "central")
                return
            interactive = sys.stdin.isatty() and sys.stdout.isatty()
            with prepared_service(interactive=interactive) as (config, listeners):
                print(f"Codex RC is available at https://127.0.0.1:{config.port}", flush=True)
                notices = None
                if (
                    getattr(sys, "frozen", False)
                    and sys.platform.startswith("linux")
                    and os.getenv("CODEX_RC_UPDATE_CHECKS", "1") != "0"
                ):
                    from .central.release_notices import ReleaseNotices

                    manifest = Path(sys._MEIPASS) / "web/portable-release.json"
                    if manifest.is_file():
                        notices = ReleaseNotices(
                            config.database.parent / "updates",
                            "stable",
                            json.loads(manifest.read_bytes())["commit"],
                        )
                serve_bound(
                    config,
                    lambda: create_central_app(
                        config, require_bootstrap=True, operational_metrics=True, notices=notices
                    ),
                    listeners,
                )
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
