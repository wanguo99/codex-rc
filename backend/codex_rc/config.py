from __future__ import annotations

import os
import stat
from ipaddress import IPv4Address, IPv4Network
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .audit import AuditPolicy
from .local_account import LocalAccount, local_account_file, local_config_directory, read_local_account


def parse_lan_host(value: str) -> str:
    """Allow an explicit RFC1918 interface address, never a wildcard bind."""
    try:
        address = IPv4Address(value)
    except ValueError as exc:
        raise ValueError("CODEX_RC_LAN_HOST must be a private LAN IPv4 address.") from exc
    if not any(
        address in IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("CODEX_RC_LAN_HOST must be a private LAN IPv4 address.")
    return str(address)


def require_lan_certificate(cert: Path, lan_host: str) -> None:
    from cryptography import x509

    certificate = x509.load_pem_x509_certificates(cert.read_bytes())[0]
    try:
        ips = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value.get_values_for_type(x509.IPAddress)
    except x509.ExtensionNotFound:
        ips = []
    if IPv4Address(lan_host) not in ips:
        raise ValueError("TLS server certificate must include CODEX_RC_LAN_HOST as an IP SAN.")


@dataclass(frozen=True)
class Config:
    socket: Path
    token: str
    origins: frozenset[str]
    tls_cert: Path
    tls_key: Path
    frontend: Path
    allowlist: frozenset[str] = frozenset()
    host: str = "127.0.0.1"
    port: int = 6201
    session_db: Path | None = None
    push_contact: str | None = None
    workspaces: tuple[Path, ...] = ()
    hsts_seconds: int = 0
    auth_mode: str = "token"
    ssh_web_socket: Path | None = None
    lan_host: str | None = None
    local_account: LocalAccount | None = None
    local_account_path: Path | None = None

    audit_policy: AuditPolicy = AuditPolicy()

    @classmethod
    def from_env(cls) -> Config:
        if os.geteuid() == 0:
            raise ValueError("Local deployment must use the unprivileged Codex Linux user.")
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
        private = local_config_directory()
        token_file = Path(os.environ.get("CODEX_RC_TOKEN_FILE", private / "access-token")).expanduser()
        if not token_file.is_file() or stat.S_IMODE(token_file.stat().st_mode) & 0o077:
            raise ValueError("Access token file must exist and be private (0600).")
        token = token_file.read_text().strip()
        if len(token) < 24:
            raise ValueError("Use a random access token of at least 24 characters.")
        port = int(os.environ.get("CODEX_RC_PORT", "6201"))
        if not 1024 <= port <= 65535:
            raise ValueError("Local service requires a valid unprivileged port.")
        account_path = local_account_file(private)
        auth_mode = os.environ.get("CODEX_RC_AUTH_MODE") or (
            "password" if account_path.exists() or account_path.is_symlink() else "token"
        )
        if auth_mode not in {"token", "password", "ssh"}:
            raise ValueError("CODEX_RC_AUTH_MODE must be password, token or ssh.")
        account = read_local_account(account_path) if auth_mode == "password" else None
        lan_host = None
        if value := os.environ.get("CODEX_RC_LAN_HOST", "").strip():
            if auth_mode == "ssh":
                raise ValueError(
                    "LAN TCP access requires Web account authentication; SSH-only stays private."
                )
            lan_host = parse_lan_host(value)
        hsts_seconds = int(os.environ.get("CODEX_RC_HSTS_SECONDS", "0"))
        if not 0 <= hsts_seconds <= 63072000:
            raise ValueError("CODEX_RC_HSTS_SECONDS must be between 0 and 63072000.")
        origins = frozenset(
            x.strip().rstrip("/")
            for x in os.environ.get(
                "CODEX_RC_ORIGINS", f"https://127.0.0.1:{port},https://localhost:{port}"
            ).split(",")
            if x.strip()
        )
        if lan_host:
            # The explicit LAN listener authorizes exactly its own browser
            # origin, not additional hosts or all members of the subnet.
            origins |= {f"https://{lan_host}:{port}"}
        for origin in origins:
            u = urlsplit(origin)
            if (
                u.scheme != "https"
                or not u.netloc
                or u.path
                or u.query
                or u.fragment
                or u.username
                or u.password
            ):
                raise ValueError("Allowed origins must be HTTPS origins without paths or credentials.")
        cert = Path(os.environ.get("CODEX_RC_TLS_CERT", private / "tls.crt")).expanduser()
        key = Path(os.environ.get("CODEX_RC_TLS_KEY", private / "tls.key")).expanduser()
        if not cert.is_file() or not key.is_file():
            raise ValueError(
                "A TLS certificate and private key are required; plaintext access is not supported."
            )
        if stat.S_IMODE(key.stat().st_mode) & 0o077:
            raise ValueError("TLS private key must be private (0600).")
        if lan_host:
            require_lan_certificate(cert, lan_host)
        return cls(
            socket=Path(
                os.environ.get("CODEX_RC_SOCKET", home / "app-server-control/app-server-control.sock")
            ).expanduser(),
            token=token,
            origins=origins,
            tls_cert=cert,
            tls_key=key,
            frontend=Path(__file__).resolve().parents[2] / "frontend/dist",
            allowlist=frozenset(
                x.strip() for x in os.environ.get("CODEX_RC_THREAD_ALLOWLIST", "").split(",") if x.strip()
            ),
            port=port,
            session_db=private / "remember-sessions.sqlite3",
            audit_policy=AuditPolicy.from_env(),
            push_contact=os.environ.get("CODEX_RC_PUSH_CONTACT") or None,
            hsts_seconds=hsts_seconds,
            auth_mode=auth_mode,
            local_account=account,
            local_account_path=account_path if auth_mode == "password" else None,
            lan_host=lan_host,
            ssh_web_socket=(
                Path(os.environ.get("CODEX_RC_SSH_WEB_SOCKET", private / f"web-{port}.sock"))
                .expanduser()
                .absolute()
                if auth_mode == "ssh"
                else None
            ),
            workspaces=tuple(
                Path(x).expanduser()
                for x in os.environ.get("CODEX_RC_WORKSPACES", "").split(os.pathsep)
                if x.strip()
            ),
        )
