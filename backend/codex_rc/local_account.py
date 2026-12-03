"""Private credentials for the single-user local Web account."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .passwords import hash_password, initial_password_hash, normalize_username


@dataclass(frozen=True)
class LocalAccount:
    username: str
    password_hash: str = field(repr=False)
    must_change_password: bool = False


def local_config_directory() -> Path:
    return Path(os.environ.get("CODEX_RC_CONFIG_DIR", Path.home() / ".config/codex-rc")).expanduser()


def local_account_file(directory: Path | None = None) -> Path:
    return Path(
        os.environ.get(
            "CODEX_RC_ACCOUNT_FILE", (directory or local_config_directory()) / "local-account.json"
        )
    ).expanduser()


def private_regular(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Local account file must be a private regular file (0600).")


def read_local_account(path: Path) -> LocalAccount:
    private_regular(path)
    try:
        with path.open("rb") as stream:
            data = json.loads(stream.read(4097))
        username = normalize_username(data["username"])
        encoded = data["passwordHash"]
        if not isinstance(encoded, str) or not encoded.startswith("$argon2id$v=19$") or len(encoded) > 512:
            raise ValueError()
        flag = data.get("mustChangePassword", False)
        if not isinstance(flag, bool):
            raise ValueError()
        return LocalAccount(username, encoded, flag)
    except (TypeError, KeyError, ValueError):
        raise ValueError("Local account configuration is invalid.") from None


def write_local_account(path: Path, username: str, password: str, *, initial=False) -> None:
    username = normalize_username(username)
    encoded = initial_password_hash(username, password) if initial else hash_password(password, minimum=8)
    store_local_account(path, LocalAccount(username, encoded, initial))


def store_local_account(path: Path, account: LocalAccount) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Local account directory must be private (0700).")
    if path.exists() or path.is_symlink():
        private_regular(path)
    fd, temp = tempfile.mkstemp(prefix=".local-account-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(
                {
                    "username": account.username,
                    "passwordHash": account.password_hash,
                    "mustChangePassword": account.must_change_password,
                },
                stream,
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
