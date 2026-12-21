"""Strict TOML configuration for explicit service startup."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path

from .message_limits import ENV_KEYS, MAXIMUM
from .mode import resolve_mode

# Only the supported settings are mapped into the existing configuration
# loader. Passwords, tokens and private keys themselves are never accepted.
COMMON = {
    "audit_retention_days": ("CODEX_RC_AUDIT_DAYS", "days"),
    "audit_capacity": ("CODEX_RC_AUDIT_CAPACITY", "capacity"),
    "port": ("CODEX_RC_PORT", "port"),
    "lan_host": ("CODEX_RC_LAN_HOST", "string"),
    "origins": ("CODEX_RC_ORIGINS", "list"),
    "tls_cert": ("CODEX_RC_TLS_CERT", "path"),
    "tls_key": ("CODEX_RC_TLS_KEY", "path"),
    "hsts_seconds": ("CODEX_RC_HSTS_SECONDS", "hsts"),
}
CENTRAL = {
    **{"max_" + key: (var, key) for key, var in ENV_KEYS.items()},
    "remember_days": ("CODEX_RC_REMEMBER_DAYS", "remember_days"),
    "initial_password_policy": ("CODEX_RC_INITIAL_PASSWORD_POLICY", "string"),
    "config_dir": ("CODEX_RC_CENTRAL_DIR", "path"),
    "ssh_known_hosts": ("CODEX_RC_SSH_KNOWN_HOSTS", "path"),
    "windows_ssh_known_hosts": ("CODEX_RC_WINDOWS_SSH_KNOWN_HOSTS", "path"),
    "ssh_direct_only": ("CODEX_RC_SSH_DIRECT_ONLY", "boolean"),
    "ssh_auto_first_use_networks": ("CODEX_RC_SSH_AUTO_FIRST_USE_NETWORKS", "list"),
    "ssh_first_use_networks": ("CODEX_RC_SSH_FIRST_USE_NETWORKS", "list"),
    "self_ssh_owner_user_id": ("CODEX_RC_SELF_SSH_OWNER_USER_ID", "string"),
    "self_ssh_endpoint": ("CODEX_RC_SELF_SSH_ENDPOINT", "string"),
    "self_ssh_socket": ("CODEX_RC_SELF_SSH_SOCKET", "path"),
    "ssh_terminal_enabled": ("CODEX_RC_SSH_TERMINAL_ENABLED", "boolean"),
    "public_registration": ("CODEX_RC_PUBLIC_REGISTRATION", "boolean"),
}


def _path(value: str, directory: Path) -> str:
    # Do not resolve symlinks: the existing credential loaders must still be
    # able to reject symlinked private files.
    if not value.strip():
        raise ValueError("Configuration paths must not be empty.")
    path = Path(value).expanduser()
    return str(directory / path) if not path.is_absolute() else str(path)


def _string(value) -> bool:
    return isinstance(value, str) and not any(c in value for c in "\x00\n\r")


def _encode(key: str, value, kind: str, directory: Path) -> str:
    if kind == "boolean":
        if type(value) is not bool:
            raise ValueError(f"Configuration field {key} must be a boolean.")
        return "1" if value else "0"
    bounds = {
        **{name: (1, getattr(MAXIMUM, name)) for name in ENV_KEYS},
        "remember_days": (0, 30),
        "port": (1024, 65535),
        "hsts": (0, 63072000),
        "days": (1, 3650),
        "capacity": (100, 1000000),
    }
    if kind in bounds:
        low, high = bounds[kind]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"Configuration field {key} must be an integer between {low} and {high}.")
        return str(value)
    if kind in {"list", "paths"}:
        delimiter = "," if kind == "list" else os.pathsep
        if not isinstance(value, list) or any(
            not _string(item) or not item.strip() or delimiter in item for item in value
        ):
            raise ValueError(f"Configuration field {key} must be an array of nonempty strings.")
        if kind == "paths":
            value = [_path(item, directory) for item in value]
            if any(delimiter in item for item in value):
                raise ValueError(f"Configuration field {key} contains an unsupported path separator.")
        return delimiter.join(value)
    if not _string(value):
        raise ValueError(f"Configuration field {key} must be a single-line string.")
    if kind == "auth" and value not in {"password", "ssh", "token"}:
        raise ValueError("Configuration field auth_mode must be password, ssh or token.")
    return _path(value, directory) if kind == "path" else value


def read_config_file(path: Path, explicit_mode: str | None = None):
    """Parse a single profile without changing the environment or accessing state."""
    path = path.expanduser().absolute()
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Invalid TOML configuration: {exc}") from None
    except UnicodeDecodeError:
        raise ValueError("Configuration file must be UTF-8 TOML.") from None

    configured_mode = data.pop("mode", None)
    if configured_mode not in (None, "central"):
        raise ValueError("Only Central configuration is supported.")
    if explicit_mode is not None and configured_mode is not None and explicit_mode != configured_mode:
        raise ValueError("Conflicting deployment mode configuration.")
    environment_mode = os.environ.get("CODEX_RC_MODE")
    mode = resolve_mode(explicit_mode or configured_mode, environment_mode)
    fields = COMMON | CENTRAL
    if any(key not in fields for key in data):
        raise ValueError(f"Unknown or unsupported configuration field for {mode} mode.")
    values = {
        env_key: _encode(key, data[key], kind, path.parent)
        for key, (env_key, kind) in fields.items()
        if key in data
    }
    return mode, values


@contextmanager
def configuration_environment(
    path: Path | None,
    explicit_mode: str | None,
    *,
    data_dir: Path | None = None,
    overrides: Mapping[str, str] | None = None,
):
    """Resolve one profile while preserving the existing environment precedence."""
    if path is None:
        mode, values = resolve_mode(explicit_mode), {}
    else:
        mode, values = read_config_file(path, explicit_mode)
    if data_dir is not None:
        state_key = CENTRAL["config_dir"][0]
        data_dir = data_dir.expanduser().absolute()
        chosen = data_dir.resolve()
        for value in (os.environ.get(state_key), values.get(state_key)):
            if value is not None and Path(value).expanduser().resolve() != chosen:
                raise ValueError("--data-dir conflicts with the configured Central state directory.")
        values[state_key] = str(data_dir)
    added = {key: value for key, value in values.items() if key not in os.environ}
    previous = {key: os.environ.get(key) for key in overrides or ()}
    os.environ.update(added)
    os.environ.update(overrides or {})
    try:
        yield mode
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        for key in added:
            os.environ.pop(key, None)
