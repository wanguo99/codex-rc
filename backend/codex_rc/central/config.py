"""Independent private configuration for the central deployment."""

from __future__ import annotations

import os
import secrets
import stat
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from ..audit import AuditPolicy
from ..config import parse_lan_host, require_lan_certificate
from .trusted_hosts import load_system_loopback_key, load_trusted_hosts, parse_endpoint


def central_directory() -> Path:
    return (
        Path(os.environ.get("CODEX_RC_CENTRAL_DIR", Path.home() / ".config/codex-rc/central"))
        .expanduser()
        .absolute()
    )


def validate_private_dir(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError(
            "Central configuration directory must be private (0700) and owned by the service user."
        )


def private_file(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Central private file must be owned by the service user and mode 0600.")


def initialize_private_directory(path: Path) -> bytes:
    if os.geteuid() == 0:
        raise ValueError("Central deployment must use an unprivileged user.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    validate_private_dir(path)
    key = path / "session-key"
    if not key.exists():
        if (path / "central.sqlite3").exists():
            raise ValueError(
                "Existing central database has no session key; restore the private configuration."
            )
        fd = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(secrets.token_bytes(32))
    return read_key(key)


def read_key(path: Path) -> bytes:
    private_file(path)
    value = path.read_bytes()
    if len(value) != 32:
        raise ValueError("Central session key is invalid.")
    return value


@dataclass(frozen=True)
class LocalTargetConfig:
    owner: str
    socket: Path
    legacy_db: Path | None = None
    allowlist: frozenset[str] = frozenset()

    def __post_init__(self):
        if str(UUID(self.owner)) != self.owner or not self.socket.is_absolute():
            raise ValueError("Local target requires a Central user ID and an absolute Unix Socket path.")
        if self.legacy_db is not None:
            if not self.legacy_db.is_absolute():
                raise ValueError("Legacy Local database path must be absolute.")
            validate_private_dir(self.legacy_db.parent)
            private_file(self.legacy_db)

    @classmethod
    def from_env(cls):
        enabled = os.environ.get("CODEX_RC_LOCAL_ENABLED")
        if enabled == "0":
            return None
        if enabled not in (None, "1"):
            raise ValueError("CODEX_RC_LOCAL_ENABLED must be 0 or 1.")
        owner = os.environ.get("CODEX_RC_LOCAL_OWNER_USER_ID")
        path = os.environ.get("CODEX_RC_LOCAL_TARGET_SOCKET")
        legacy = os.environ.get("CODEX_RC_LOCAL_LEGACY_DB")
        allowlist = frozenset(filter(None, os.environ.get("CODEX_RC_LOCAL_TARGET_ALLOWLIST", "").split(",")))
        if enabled is None and not any((owner, path, legacy, allowlist)):
            return None
        if not owner or not path:
            raise ValueError("Configure local_owner_user_id and local_socket together.")
        return cls(owner, Path(path), Path(legacy) if legacy else None, allowlist)


@dataclass(frozen=True)
class SelfSSHConfig:
    """An explicit owner, endpoint and fixed service-owned Socket, without Local."""

    owner: str
    endpoint: tuple[str, int]
    socket: Path
    canonical_socket: Path = field(init=False)

    def __post_init__(self):
        if str(UUID(self.owner)) != self.owner or not self.socket.is_absolute():
            raise ValueError("Self SSH requires an explicit Central user UUID and absolute Socket.")
        address, port = self.endpoint
        if parse_endpoint(f"[{address}]:{port}") != self.endpoint:
            raise ValueError("Invalid Self SSH endpoint.")
        if self.socket == Path("/") or ".." in self.socket.parts:
            raise ValueError("Invalid Self SSH Socket.")
        object.__setattr__(self, "canonical_socket", self.socket.resolve())

    @classmethod
    def from_env(cls):
        owner = os.environ.get("CODEX_RC_SELF_SSH_OWNER_USER_ID")
        endpoint = os.environ.get("CODEX_RC_SELF_SSH_ENDPOINT")
        socket = os.environ.get("CODEX_RC_SELF_SSH_SOCKET")
        if not any((owner, endpoint, socket)):
            return None
        if not all((owner, endpoint, socket)):
            raise ValueError(
                "Configure self_ssh_owner_user_id, self_ssh_endpoint and self_ssh_socket together."
            )
        return cls(owner, parse_endpoint(endpoint), Path(socket))


@dataclass(frozen=True)
class CentralConfig:
    database: Path
    session_key: bytes
    origins: frozenset[str]
    tls_cert: Path
    tls_key: Path
    frontend: Path
    host: str = "127.0.0.1"
    port: int = 6202
    hsts_seconds: int = 0
    lan_host: str | None = None
    push_contact: str | None = None
    ssh_hosts: dict[tuple[str, int], str] = field(default_factory=dict, repr=False)

    audit_policy: AuditPolicy = AuditPolicy()
    remember_days: int = 30
    initial_password_policy: str = "manual"
    local_target: LocalTargetConfig | None = None
    ssh_direct_only: bool = False
    ssh_user_known_hosts: Path | None = None
    public_registration: bool = False
    windows_ssh_hosts: dict[tuple[str, int], str] = field(default_factory=dict, repr=False)
    self_ssh: SelfSSHConfig | None = None

    def __post_init__(self):
        if not 0 <= self.remember_days <= 30 or self.initial_password_policy not in {"manual", "random"}:
            raise ValueError("Invalid Central login policy.")
        if self.local_target and self.local_target.legacy_db == self.database:
            raise ValueError("Central and legacy Local state must use different databases.")
        if self.self_ssh and (not self.ssh_direct_only or self.local_target):
            raise ValueError("Self SSH requires direct pinned SSH and Local disabled.")
        if self.ssh_direct_only and not self.ssh_hosts:
            raise ValueError("Direct SSH enrollment requires a trusted host list.")

    @classmethod
    def from_env(cls) -> CentralConfig:
        if os.geteuid() == 0:
            raise ValueError("Central deployment must use an unprivileged user.")
        directory = central_directory()
        validate_private_dir(directory)
        # The central Web identity is independent of the old local access token.
        if os.environ.get("CODEX_RC_AUTH_MODE") is not None:
            raise ValueError("Local CODEX_RC_AUTH_MODE is not applicable to central deployment.")
        lan_value = os.environ.get("CODEX_RC_LAN_HOST", "").strip()
        lan_host = parse_lan_host(lan_value) if lan_value else None
        port = int(os.environ.get("CODEX_RC_PORT", "6202"))
        if not 1024 <= port <= 65535:
            raise ValueError("Central service port must be unprivileged and valid.")
        origins = frozenset(
            x.strip().rstrip("/")
            for x in os.environ.get(
                "CODEX_RC_ORIGINS", f"https://127.0.0.1:{port},https://localhost:{port}"
            ).split(",")
            if x.strip()
        )
        if lan_host:
            origins |= {f"https://{lan_host}:{port}"}
        if not origins:
            raise ValueError("At least one HTTPS origin is required.")
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme != "https"
                or not parsed.netloc
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError("Central origins must be HTTPS origins without paths or credentials.")
        cert = Path(os.environ.get("CODEX_RC_TLS_CERT", directory / "tls.crt")).expanduser()
        key = Path(os.environ.get("CODEX_RC_TLS_KEY", directory / "tls.key")).expanduser()
        if not cert.is_file():
            raise ValueError("Central HTTPS certificate is required.")
        private_file(key)
        if lan_host:
            require_lan_certificate(cert, lan_host)
        hsts = int(os.environ.get("CODEX_RC_HSTS_SECONDS", "0"))
        if not 0 <= hsts <= 63072000:
            raise ValueError("Invalid HSTS duration.")
        direct = os.environ.get("CODEX_RC_SSH_DIRECT_ONLY") == "1"
        hosts = os.environ.get("CODEX_RC_SSH_KNOWN_HOSTS")
        windows_hosts = os.environ.get("CODEX_RC_WINDOWS_SSH_KNOWN_HOSTS")
        pins = load_trusted_hosts(Path(hosts).expanduser()) if hosts else {}
        if direct and (loopback := load_system_loopback_key()):
            pins["127.0.0.1", 22] = loopback
        return cls(
            directory / "central.sqlite3",
            read_key(directory / "session-key"),
            origins,
            cert,
            key,
            Path(__file__).resolve().parents[3] / "frontend/dist",
            port=port,
            hsts_seconds=hsts,
            lan_host=lan_host,
            remember_days=int(os.environ.get("CODEX_RC_REMEMBER_DAYS", "30")),
            initial_password_policy=os.environ.get("CODEX_RC_INITIAL_PASSWORD_POLICY", "manual"),
            audit_policy=AuditPolicy.from_env(),
            local_target=LocalTargetConfig.from_env(),
            self_ssh=SelfSSHConfig.from_env(),
            ssh_direct_only=direct,
            ssh_user_known_hosts=Path.home() / ".ssh/known_hosts" if direct else None,
            public_registration=os.environ.get("CODEX_RC_PUBLIC_REGISTRATION") == "1",
            push_contact=os.environ.get("CODEX_RC_CENTRAL_PUSH_CONTACT") or None,
            ssh_hosts=pins,
            windows_ssh_hosts=load_trusted_hosts(Path(windows_hosts).expanduser()) if windows_hosts else {},
        )
