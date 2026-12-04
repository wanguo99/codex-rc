"""Shared Web account password hashing, independent of deployment mode."""

from __future__ import annotations

import re
import secrets

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id


def normalize_username(value: str) -> str:
    name = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", name):
        raise ValueError("用户名需为 3–40 位字母、数字、点、下划线或短横线。")
    return name


def hash_password(password: str, *, minimum: int = 12) -> str:
    if not minimum <= len(password) <= 256 or len(password.encode()) > 1024:
        raise ValueError(f"密码需为 {minimum}–256 个字符。")
    return Argon2id(
        salt=secrets.token_bytes(16), length=32, iterations=3, lanes=1, memory_cost=65536
    ).derive_phc_encoded(password.encode())


def needs_upgrade(encoded: str) -> bool:
    fields = encoded.split("$")
    if len(fields) != 6 or fields[1:3] != ["argon2id", "v=19"]:
        return True
    try:
        params = dict(part.split("=") for part in fields[3].split(","))
        return any(int(params[k]) < v for k, v in (("m", 65536), ("t", 3), ("p", 1)))
    except (ValueError, KeyError):
        return True


def verify_password(password: str, encoded: str) -> bool:
    try:
        Argon2id.verify_phc_encoded(password.encode(), encoded)
        return True
    except (InvalidKey, ValueError):
        return False


def initial_password_hash(username: str, password: str) -> str:
    """The explicit bootstrap administrator may start with the documented default."""
    return hash_password(password, minimum=5 if username == password == "admin" else 12)


def replacement_password_hash(username: str, current: str, replacement: str) -> str:
    if replacement == current or replacement.casefold() == username.casefold():
        raise ValueError("新密码不能与当前密码或用户名相同。")
    return hash_password(replacement)


def trusted_bootstrap_listener(request, config) -> bool:
    """The shared FRP loopback listener cannot establish physical LAN presence."""
    from urllib.parse import urlsplit

    server = request.scope.get("server")
    if not server:
        return False
    if config.lan_host:
        return server[0] == config.lan_host
    loopback = {"127.0.0.1", "localhost", "::1"}
    return server[0] in loopback and all(urlsplit(origin).hostname in loopback for origin in config.origins)
