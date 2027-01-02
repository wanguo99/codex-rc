"""Strict TOML configuration for explicit service startup."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path

from .message_limits import ENV_KEYS, MAXIMUM

# Only the supported settings are mapped into the existing configuration
# loader. Passwords, tokens and private keys themselves are never accepted.
FIELDS = {
    "audit_retention_days": ("CODEX_RC_AUDIT_DAYS", "days"),
    "audit_capacity": ("CODEX_RC_AUDIT_CAPACITY", "capacity"),
    "port": ("CODEX_RC_PORT", "port"),
    "lan_host": ("CODEX_RC_LAN_HOST", "string"),
    "origins": ("CODEX_RC_ORIGINS", "list"),
    "tls_cert": ("CODEX_RC_TLS_CERT", "path"),
    "tls_key": ("CODEX_RC_TLS_KEY", "path"),
    "hsts_seconds": ("CODEX_RC_HSTS_SECONDS", "hsts"),
    **{"max_" + key: (var, key) for key, var in ENV_KEYS.items()},
    "remember_days": ("CODEX_RC_REMEMBER_DAYS", "remember_days"),
    "initial_password_policy": ("CODEX_RC_INITIAL_PASSWORD_POLICY", "string"),
    "config_dir": ("CODEX_RC_CENTRAL_DIR", "path"),
    "ssh_known_hosts": ("CODEX_RC_SSH_KNOWN_HOSTS", "path"),
    "windows_ssh_known_hosts": ("CODEX_RC_WINDOWS_SSH_KNOWN_HOSTS", "path"),
    "ssh_direct_only": ("CODEX_RC_SSH_DIRECT_ONLY", "boolean"),
    "ssh_auto_first_use_networks": ("CODEX_RC_SSH_AUTO_FIRST_USE_NETWORKS", "list"),
    "ssh_first_use_networks": ("CODEX_RC_SSH_FIRST_USE_NETWORKS", "list"),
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
    if kind == "list":
        if not isinstance(value, list) or any(
            not _string(item) or not item.strip() or "," in item for item in value
        ):
            raise ValueError(f"Configuration field {key} must be an array of nonempty strings.")
        return ",".join(value)
    if not _string(value):
        raise ValueError(f"Configuration field {key} must be a single-line string.")
    return _path(value, directory) if kind == "path" else value


def validate_environment():
    """Reject retired settings before startup can create a private directory or key."""
    if "CODEX_RC_SELF_SSH_OWNER_USER_ID" in os.environ:
        raise ValueError(
            "Remove CODEX_RC_SELF_SSH_OWNER_USER_ID. Self SSH now requires each user's SSH authentication."
        )
    # Existing v2 service units may still assert this value. It never selects a store.
    if os.environ.get("CODEX_RC_MODE") not in (None, "central"):
        raise ValueError("Unsupported CODEX_RC_MODE. Remove the old deployment settings before startup.")
    for name in ("CODEX_RC_CONFIG_DIR", "CODEX_RC_AUTH_MODE"):
        if name in os.environ:
            raise ValueError(f"{name} is retired. Check the service configuration before startup.")
    if any(
        name in os.environ
        for name in (
            "CODEX_RC_LOCAL_ENABLED",
            "CODEX_RC_LOCAL_OWNER_USER_ID",
            "CODEX_RC_LOCAL_TARGET_SOCKET",
            "CODEX_RC_LOCAL_LEGACY_DB",
            "CODEX_RC_LOCAL_TARGET_ALLOWLIST",
        )
    ):
        raise ValueError("Direct Local targets are retired. Configure an SSH environment instead.")


def read_config_file(path: Path) -> dict[str, str]:
    """Parse a single profile without changing the environment or accessing state."""
    path = path.expanduser().absolute()
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Invalid TOML configuration: {exc}") from None
    except UnicodeDecodeError:
        raise ValueError("Configuration file must be UTF-8 TOML.") from None

    # The old v2 declaration is inert. Never discard a conflicting profile.
    if data.pop("mode", None) not in (None, "central"):
        raise ValueError("Unsupported deployment mode in the configuration file.")
    if "self_ssh_owner_user_id" in data:
        raise ValueError(
            "Remove self_ssh_owner_user_id. Self SSH now requires each user's SSH authentication."
        )
    if any(key not in FIELDS for key in data):
        raise ValueError("Unknown or unsupported configuration field.")
    return {
        env_key: _encode(key, data[key], kind, path.parent)
        for key, (env_key, kind) in FIELDS.items()
        if key in data
    }


@contextmanager
def configuration_environment(
    path: Path | None,
    *,
    data_dir: Path | None = None,
    overrides: Mapping[str, str] | None = None,
):
    """Resolve one profile while preserving the existing environment precedence."""
    validate_environment()
    values = read_config_file(path) if path is not None else {}
    if data_dir is not None:
        state_key = FIELDS["config_dir"][0]
        data_dir = data_dir.expanduser().absolute()
        chosen = data_dir.resolve()
        for value in (os.environ.get(state_key), values.get(state_key)):
            if value is not None and Path(value).expanduser().resolve() != chosen:
                raise ValueError("--data-dir conflicts with the configured state directory.")
        values[state_key] = str(data_dir)
    added = {key: value for key, value in values.items() if key not in os.environ}
    previous = {key: os.environ.get(key) for key in overrides or ()}
    os.environ.update(added)
    os.environ.update(overrides or {})
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        for key in added:
            os.environ.pop(key, None)
