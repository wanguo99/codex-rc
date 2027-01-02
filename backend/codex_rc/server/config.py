"""Private service configuration and SSH enrollment settings."""

from __future__ import annotations

import ipaddress
import os
import secrets
import sys
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from ..message_limits import MessageLimits
from ..audit import AuditPolicy
from ..config import parse_lan_host, require_lan_certificate
from ..platform import host
from ..config_file import validate_environment
from .ssh_connector import LINUX_DEFAULT_SOCKET_SUFFIX
from .trusted_hosts import load_system_loopback_key, load_trusted_hosts, parse_endpoint


_CODEX_DAEMON_ROOT = Path("/tmp")
_SYSTEM_SSH_ENDPOINT = ("127.0.0.1", 22)
private_file = host.private_file
validate_private_dir = host.validate_private_dir


def state_directory() -> Path:
    # Provisioning commands also resolve this path without a startup profile.
    validate_environment()
    directory = os.environ.get("CODEX_RC_CENTRAL_DIR")
    if directory is not None and not directory.strip():
        raise ValueError("CODEX_RC_CENTRAL_DIR must not be empty.")
    return Path(directory or host.default_state_directory()).expanduser().absolute()


def initialize_private_directory(path: Path) -> bytes:
    host.require_unprivileged()
    host.ensure_private_directory(path, parents=True, exist_ok=True)
    key = path / "session-key"
    if not key.exists():
        if (path / "central.sqlite3").exists():
            raise ValueError("Existing database has no session key. Restore the private configuration.")
        with host.create_private_exclusive(key) as stream:
            stream.write(secrets.token_bytes(32))
    return read_key(key)


def read_key(path: Path) -> bytes:
    with host.open_private_read(path) as stream:
        value = stream.read(33)
    if len(value) != 32:
        raise ValueError("Web session key is invalid.")
    return value


def listen_from_env():
    lan_value = os.environ.get("CODEX_RC_LAN_HOST", "").strip()
    lan_host = parse_lan_host(lan_value) if lan_value else None
    port = int(os.environ.get("CODEX_RC_PORT", "6202"))
    if not 1024 <= port <= 65535:
        raise ValueError("Service port must be unprivileged and valid.")
    return lan_host, port


@dataclass(frozen=True)
class SelfSSHConfig:
    """A pinned loopback endpoint and fixed service-owned Socket via SSH."""

    endpoint: tuple[str, int]
    socket: Path
    canonical_socket: Path = field(init=False)
    late_native_socket: Path | None = field(init=False, default=None)

    def __post_init__(self):
        address, port = self.endpoint
        if (
            parse_endpoint(f"[{address}]:{port}") != self.endpoint
            or not ipaddress.ip_address(address).is_loopback
        ):
            raise ValueError("Self SSH requires a loopback endpoint.")
        if not self.socket.is_absolute() or self.socket == Path("/") or ".." in self.socket.parts:
            raise ValueError("Invalid Self SSH Socket.")
        if (self.socket.parent.name, self.socket.name) == ("app-server-control", "app-server-control.sock"):
            try:
                self.socket.lstat()
            except FileNotFoundError:
                # Native Linux Codex may create the rendezvous alias after RC starts.
                # Bind the exception to the physical path derived from the configured alias.
                canonical = self.socket.parent.resolve() / self.socket.name
                digest = sha256(os.fsencode(canonical)).hexdigest()
                protected = _CODEX_DAEMON_ROOT / f"codex-daemon-{os.geteuid()}" / digest
                object.__setattr__(self, "canonical_socket", canonical)
                object.__setattr__(self, "late_native_socket", protected)
                return
        object.__setattr__(self, "canonical_socket", self.socket.resolve())

    @classmethod
    def from_env(cls):
        validate_environment()
        endpoint = os.environ.get("CODEX_RC_SELF_SSH_ENDPOINT")
        socket = os.environ.get("CODEX_RC_SELF_SSH_SOCKET")
        if endpoint is None and socket is None:
            return None
        if not endpoint or not socket:
            raise ValueError("Configure self_ssh_endpoint and self_ssh_socket together.")
        if sys.platform == "win32":
            raise ValueError("The Windows controller requires independently verified remote SSH targets.")
        return cls(parse_endpoint(endpoint), Path(socket))

    @classmethod
    def linux_default(cls):
        """Capture the system account's standard alias, independent of HOME and Web identity."""
        import pwd

        try:
            home = Path(pwd.getpwuid(os.geteuid()).pw_dir)
            if not home.is_absolute() or home == Path("/"):
                return None
            return cls(_SYSTEM_SSH_ENDPOINT, home / LINUX_DEFAULT_SOCKET_SUFFIX.lstrip("/"))
        except (KeyError, OSError, RuntimeError, ValueError):
            # An unavailable local account or unsafe alias must not disable remote SSH.
            return None


@dataclass(frozen=True)
class ServerConfig:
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
    ssh_hosts: dict[tuple[str, int], str] = field(default_factory=dict, repr=False)

    audit_policy: AuditPolicy = AuditPolicy()
    remember_days: int = 30
    initial_password_policy: str = "manual"
    ssh_direct_only: bool = False
    ssh_user_known_hosts: Path | None = None
    ssh_auto_first_use_networks: tuple[str, ...] = ()
    ssh_first_use_networks: tuple[str, ...] = ()
    public_registration: bool = False
    ssh_terminal_enabled: bool = False
    windows_ssh_hosts: dict[tuple[str, int], str] = field(default_factory=dict, repr=False)
    self_ssh: SelfSSHConfig | None = None
    message_limits: MessageLimits = MessageLimits()

    def __post_init__(self):
        if not 0 <= self.remember_days <= 30 or self.initial_password_policy not in {"manual", "random"}:
            raise ValueError("Invalid Web login policy.")
        if self.self_ssh and not self.ssh_direct_only:
            raise ValueError("Self SSH requires direct pinned SSH.")
        if self.ssh_first_use_networks or self.ssh_auto_first_use_networks:
            from .first_use_ssh import parse_first_use_networks

            if sys.platform == "win32" or not self.ssh_direct_only:
                raise ValueError("SSH first-use networks require direct SSH enrollment on Linux.")
            parse_first_use_networks(self.ssh_first_use_networks + self.ssh_auto_first_use_networks)
        if self.ssh_direct_only and not (
            self.ssh_hosts
            or self.ssh_user_known_hosts
            or self.ssh_first_use_networks
            or self.ssh_auto_first_use_networks
        ):
            raise ValueError("Direct SSH enrollment requires a source of trusted hosts.")

    @classmethod
    def from_env(cls) -> ServerConfig:
        host.require_unprivileged()
        directory = state_directory()
        validate_private_dir(directory)
        lan_host, port = listen_from_env()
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
                raise ValueError("Allowed origins must be HTTPS origins without paths or credentials.")
        cert = Path(os.environ.get("CODEX_RC_TLS_CERT", directory / "tls.crt")).expanduser()
        key = Path(os.environ.get("CODEX_RC_TLS_KEY", directory / "tls.key")).expanduser()
        if not cert.is_file():
            raise ValueError("HTTPS certificate is required.")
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
        self_ssh = SelfSSHConfig.from_env()
        if sys.platform != "win32" and direct and (loopback := load_system_loopback_key()):
            pins[_SYSTEM_SSH_ENDPOINT] = loopback
            if sys.platform == "linux" and self_ssh is None:
                self_ssh = SelfSSHConfig.linux_default()
        return cls(
            directory / "central.sqlite3",
            read_key(directory / "session-key"),
            origins,
            cert,
            key,
            Path(sys._MEIPASS) / "web"
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[3] / "frontend/dist",
            port=port,
            hsts_seconds=hsts,
            lan_host=lan_host,
            remember_days=int(os.environ.get("CODEX_RC_REMEMBER_DAYS", "30")),
            initial_password_policy=os.environ.get("CODEX_RC_INITIAL_PASSWORD_POLICY", "manual"),
            message_limits=MessageLimits.from_env(),
            audit_policy=AuditPolicy.from_env(),
            self_ssh=self_ssh,
            ssh_direct_only=direct,
            ssh_user_known_hosts=Path.home() / ".ssh/known_hosts"
            if direct and sys.platform != "win32"
            else None,
            ssh_auto_first_use_networks=tuple(
                filter(None, os.environ.get("CODEX_RC_SSH_AUTO_FIRST_USE_NETWORKS", "").split(","))
            ),
            ssh_first_use_networks=tuple(
                filter(None, os.environ.get("CODEX_RC_SSH_FIRST_USE_NETWORKS", "").split(","))
            ),
            ssh_terminal_enabled=os.environ.get("CODEX_RC_SSH_TERMINAL_ENABLED") == "1",
            public_registration=os.environ.get("CODEX_RC_PUBLIC_REGISTRATION") == "1",
            ssh_hosts=pins,
            windows_ssh_hosts=load_trusted_hosts(Path(windows_hosts).expanduser()) if windows_hosts else {},
        )
