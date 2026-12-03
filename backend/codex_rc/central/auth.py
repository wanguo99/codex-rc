"""Independent Web identities; no SSH credentials or local token reuse."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import secrets
from collections import deque
from time import monotonic, time

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from fastapi import HTTPException

from .repository import CentralIdentity, CentralRepository

SESSION_SECONDS = 8 * 3600
REMEMBER_SECONDS = 30 * 86400
RECENT_SECONDS = 15 * 60


def normalize_username(value: str) -> str:
    name = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", name):
        raise ValueError("用户名需为 3–40 位字母、数字、点、下划线或短横线。")
    return name


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 256 or len(password.encode()) > 1024:
        raise ValueError("密码需为 12–256 个字符。")
    return Argon2id(
        salt=secrets.token_bytes(16), length=32, iterations=3, lanes=1, memory_cost=65536
    ).derive_phc_encoded(password.encode())


def verify_password(password: str, encoded: str) -> bool:
    try:
        Argon2id.verify_phc_encoded(password.encode(), encoded)
        return True
    except (InvalidKey, ValueError):
        return False


class CentralAuth:
    def __init__(self, repo: CentralRepository, key: bytes):
        if len(key) != 32:
            raise ValueError("Central session key must have 32 bytes.")
        self.repo, self.key = repo, key
        self.kdf_slots = asyncio.Semaphore(2)
        self.dummy = hash_password(secrets.token_urlsafe(24))
        self.login_attempts: deque[float] = deque()
        self.login_buckets: dict[str, deque[float]] = {}
        self.requests: dict[str, deque[float]] = {}

    def digest(self, value: str, purpose="session") -> str:
        return hmac.new(
            self.key, f"codex-rc:central:{purpose}:".encode() + value.encode(), hashlib.sha256
        ).hexdigest()

    @staticmethod
    def trim(queue, now):
        while queue and queue[0] < now - 60:
            queue.popleft()

    def limit_login(self, username: str, source: str):
        now = monotonic()
        self.trim(self.login_attempts, now)
        if len(self.login_attempts) >= 40:
            raise HTTPException(429, "登录尝试过多，请稍候。")
        self.login_buckets = {k: v for k, v in self.login_buckets.items() if v and v[-1] >= now - 60}
        keys = [self.digest(username, "login-name"), self.digest(source, "login-source")]
        queues = [self.login_buckets.setdefault(key, deque()) for key in keys]
        for queue, limit in zip(queues, (8, 20)):
            self.trim(queue, now)
            if len(queue) >= limit:
                raise HTTPException(429, "登录尝试过多，请稍候。")
        self.login_attempts.append(now)
        for queue in queues:
            queue.append(now)

    def limit(self, identity: CentralIdentity):
        now = monotonic()
        queue = self.requests.setdefault(identity.device_id, deque())
        self.trim(queue, now)
        if len(queue) >= 600:
            raise HTTPException(429, "请求频率过高，请稍后重试。")
        queue.append(now)
        if len(self.requests) > 512:
            self.requests = {k: v for k, v in self.requests.items() if v and v[-1] >= now - 60}

    async def login(self, username: str, password: str, remember: bool, source: str):
        try:
            username = normalize_username(username)
        except ValueError:
            username = ""
        self.limit_login(username, source)
        async with self.kdf_slots:
            row = await asyncio.to_thread(self.repo.login_record, username)
            encoded = row["password_hash"] if row else self.dummy
            valid = await asyncio.to_thread(verify_password, password, encoded)
            if not row or not row["enabled"] or not valid:
                self.repo.audit(None, "login", "rejected")
                raise HTTPException(401, "用户名或密码不正确。")
            token = secrets.token_urlsafe(32)
            try:
                self.repo.issue(
                    row["id"],
                    encoded,
                    self.digest(token),
                    time() + (REMEMBER_SECONDS if remember else SESSION_SECONDS),
                )
            except ValueError:
                raise HTTPException(409, "账户状态或设备容量已变化。") from None
        identity = self.identity(token)
        if identity is None:
            raise HTTPException(401, "账户状态已变化。")
        self.repo.audit(identity, "login", "success")
        return token

    def identity(self, token: str | None):
        if not token or len(token) > 128:
            return None
        return self.repo.identity(self.digest(token))

    async def confirm(self, identity: CentralIdentity, password: str, source: str):
        self.limit_login(identity.username, source)
        async with self.kdf_slots:
            row = self.repo.login_record(identity.username)
            if not row or not await asyncio.to_thread(verify_password, password, row["password_hash"]):
                self.repo.audit(identity, "identity.confirm", "rejected")
                raise HTTPException(403, "账号密码不正确。")
            with self.repo.db(write=True) as db:
                # Refresh only this device's authentication time. The token and
                # absolute login deadline remain tied to the original session.
                matched = db.execute(
                    """UPDATE web_sessions SET issued_at=? WHERE user_id=? AND device_id=?
                    AND issued_at=? AND expires_at>? AND EXISTS(SELECT 1 FROM users u JOIN devices d
                    ON u.id=d.user_id WHERE u.id=? AND u.enabled=1 AND u.password_hash=? AND d.id=? AND d.revoked_at IS NULL)""",
                    (
                        time(),
                        identity.user_id,
                        identity.device_id,
                        identity.issued_at,
                        time(),
                        identity.user_id,
                        row["password_hash"],
                        identity.device_id,
                    ),
                ).rowcount
                if not matched:
                    raise HTTPException(409, "登录状态已变化，请刷新。")
        self.repo.audit(identity, "identity.confirm", "success")

    async def new_user(self, username: str, password: str, actor: CentralIdentity):
        username = normalize_username(username)
        async with self.kdf_slots:
            encoded = await asyncio.to_thread(hash_password, password)
        return self.repo.create_user(username, encoded, actor)

    @staticmethod
    def require_recent(identity: CentralIdentity):
        if time() - identity.issued_at > RECENT_SECONDS:
            raise HTTPException(403, "请在工作台确认账号身份后重试。")
