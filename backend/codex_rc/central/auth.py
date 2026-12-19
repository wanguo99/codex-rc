"""Independent Web identities; no SSH credentials or local token reuse."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
from collections import deque
from time import monotonic, time

from fastapi import HTTPException

from .repository import MAX_WEB_SESSIONS, CentralIdentity, CentralRepository, DeviceCapacityReached
from .session_keys import active as active_session_key
from .web_identity import recently_confirmed
from ..passwords import (
    normalize_username,
    hash_password,
    verify_password,
    replacement_password_hash,
    needs_upgrade,
)

SESSION_SECONDS = 8 * 3600
REMEMBER_SECONDS = 30 * 86400


class RecentAuthRequired(HTTPException):
    """Only raised by the pre-operation recent Web identity gate."""

    def __init__(self):
        super().__init__(403, "此操作需要重新验证当前 Web 账号身份。")


class CentralAuth:
    def __init__(self, repo: CentralRepository, key: bytes, *, remember_days=30):
        if len(key) != 32:
            raise ValueError("Central session key must have 32 bytes.")
        self.repo = repo
        self.remember_seconds = remember_days * 86400
        with repo.db() as db:
            _, self.key = active_session_key(db, key)
        self.kdf_slots = asyncio.Semaphore(2)
        self.dummy = hash_password(secrets.token_urlsafe(24))
        self.login_attempts: deque[float] = deque()
        self.login_buckets: dict[str, deque[float]] = {}
        self.registration_attempts: deque[float] = deque()
        self.registration_buckets: dict[str, deque[float]] = {}
        self.recovery_attempts: deque[float] = deque()
        self.recovery_buckets: dict[str, deque[float]] = {}
        self.requests: dict[str, deque[float]] = {}
        self.user_requests: dict[str, deque[float]] = {}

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

    def limit_registration(self, source: str):
        self._limit_account_action(
            (self.digest(source, "register-source"),), self.registration_attempts, self.registration_buckets
        )

    def limit_recovery(self, username: str, source: str):
        self._limit_account_action(
            (self.digest(username, "recovery-name"), self.digest(source, "recovery-source")),
            self.recovery_attempts,
            self.recovery_buckets,
        )

    def _limit_account_action(self, keys, attempts, buckets):
        now = monotonic()
        self.trim(attempts, now)
        for key, queue in list(buckets.items()):
            self.trim(queue, now)
            if not queue:
                del buckets[key]
        if len(attempts) >= 20 or any(len(buckets.get(key, ())) >= 5 for key in keys):
            raise HTTPException(429, "请求次数过多，请稍后重试。")
        attempts.append(now)
        for key in keys:
            buckets.setdefault(key, deque()).append(now)

    def limit(self, identity: CentralIdentity):
        now = monotonic()
        device = self.requests.setdefault(identity.device_id, deque())
        user = self.user_requests.setdefault(identity.user_id, deque())
        for queue, limit in ((device, 600), (user, 1800)):
            self.trim(queue, now)
            if len(queue) >= limit:
                raise HTTPException(429, "请求频率过高，请稍后重试。")
        device.append(now)
        user.append(now)
        if len(self.requests) > 512:
            self.requests = {k: v for k, v in self.requests.items() if v and v[-1] >= now - 60}
        if len(self.user_requests) > 128:
            self.user_requests = {k: v for k, v in self.user_requests.items() if v and v[-1] >= now - 60}

    async def login(
        self,
        username: str,
        password: str,
        remember: bool,
        source: str,
        *,
        bootstrap_allowed=True,
        previous_token: str | None = None,
    ):
        try:
            username = normalize_username(username)
        except ValueError:
            username = ""
        self.limit_login(username, source)
        async with self.kdf_slots:
            row = await asyncio.to_thread(self.repo.login_record, username)
            encoded = row["password_hash"] if row and row["enabled"] else self.dummy
            valid = await asyncio.to_thread(verify_password, password, encoded)
            if not row or not row["enabled"] or not valid:
                self.repo.audit(None, "login", "rejected")
                raise HTTPException(401, "用户名或密码不正确。")
            if row["must_change_password"] and username == password == "admin" and not bootstrap_allowed:
                raise HTTPException(403, "请在直连可信局域网完成初始密码设置。")
            upgraded_hash = None
            if needs_upgrade(encoded):
                upgraded_hash = await asyncio.to_thread(hash_password, password, minimum=1)
            token = secrets.token_urlsafe(32)
            try:
                self.repo.issue(
                    row["id"],
                    encoded,
                    self.digest(token),
                    time()
                    + (self.remember_seconds if remember and self.remember_seconds else SESSION_SECONDS),
                    upgraded_hash=upgraded_hash,
                    previous_digest=self.digest(previous_token)
                    if previous_token and len(previous_token) <= 128
                    else None,
                )
            except DeviceCapacityReached:
                raise HTTPException(
                    409,
                    f"此账号已有 {MAX_WEB_SESSIONS} 个有效网页登录。请在已登录页面的「连接管理 → 可信设备」中撤销不用的登录，或等待登录过期后重试。",
                ) from None
            except ValueError:
                raise HTTPException(409, "登录期间账户状态已变化，请使用当前密码重新登录。") from None
        identity = self.identity(token)
        if identity is None:
            raise HTTPException(401, "账户状态已变化。")
        self.repo.audit(identity, "login", "success")
        return token

    def identity(self, token: str | None):
        if not token or len(token) > 128:
            return None
        return self.repo.identity(self.digest(token))

    def logout(self, identity: CentralIdentity):
        try:
            self.repo.revoke(identity.user_id, identity.device_id)
        except KeyError:
            pass
        self.repo.audit(identity, "logout", "success")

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

    @staticmethod
    def requires_password_change(identity: CentralIdentity):
        return identity.must_change_password

    async def change_password(
        self, identity, current, replacement, remember, source, *, bootstrap_allowed=True
    ):
        self.limit_login(identity.username, source)
        async with self.kdf_slots:
            row = self.repo.login_record(identity.username)
            if not row or not await asyncio.to_thread(verify_password, current, row["password_hash"]):
                self.repo.audit(identity, "password.change", "rejected")
                raise HTTPException(403, "当前密码不正确。")
            if (
                row["must_change_password"]
                and identity.username == current == "admin"
                and not bootstrap_allowed
            ):
                raise HTTPException(403, "请在直连可信局域网完成初始密码设置。")
            try:
                encoded = await asyncio.to_thread(
                    replacement_password_hash, identity.username, current, replacement
                )
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            self.repo.change_password(identity, row["password_hash"], encoded)
            token = secrets.token_urlsafe(32)
            try:
                self.repo.issue(
                    identity.user_id,
                    encoded,
                    self.digest(token),
                    time()
                    + (self.remember_seconds if remember and self.remember_seconds else SESSION_SECONDS),
                )
            except ValueError:
                raise HTTPException(409, "密码已更新，请使用新密码重新登录。") from None
        return token

    async def new_user(self, username: str, password: str, actor: CentralIdentity, *, role="user"):
        username = normalize_username(username)
        async with self.kdf_slots:
            encoded = await asyncio.to_thread(hash_password, password)
        return self.repo.create_user(username, encoded, actor, must_change_password=True, role=role)

    @staticmethod
    def require_recent(identity: CentralIdentity):
        if not recently_confirmed(identity.issued_at, time()):
            raise RecentAuthRequired()
