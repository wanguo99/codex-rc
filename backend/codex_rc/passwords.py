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


def verify_password(password: str, encoded: str) -> bool:
    try:
        Argon2id.verify_phc_encoded(password.encode(), encoded)
        return True
    except (InvalidKey, ValueError):
        return False
