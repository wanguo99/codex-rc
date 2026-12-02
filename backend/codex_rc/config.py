from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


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

    @classmethod
    def from_env(cls) -> Config:
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
        private = Path(os.environ.get("CODEX_RC_CONFIG_DIR", Path.home() / ".config/codex-rc")).expanduser()
        token_file = Path(os.environ.get("CODEX_RC_TOKEN_FILE", private / "access-token")).expanduser()
        if not token_file.is_file() or stat.S_IMODE(token_file.stat().st_mode) & 0o077:
            raise ValueError("Access token file must exist and be private (0600).")
        token = token_file.read_text().strip()
        if len(token) < 24:
            raise ValueError("Use a random access token of at least 24 characters.")
        port = int(os.environ.get("CODEX_RC_PORT", "6201"))
        auth_mode = os.environ.get("CODEX_RC_AUTH_MODE", "token")
        if auth_mode not in {"token", "ssh"}:
            raise ValueError("CODEX_RC_AUTH_MODE must be token or ssh.")
        if auth_mode == "ssh" and os.geteuid() == 0:
            raise ValueError("SSH-only mode must run as the unprivileged Codex Linux user.")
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
            push_contact=os.environ.get("CODEX_RC_PUSH_CONTACT") or None,
            hsts_seconds=hsts_seconds,
            auth_mode=auth_mode,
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
