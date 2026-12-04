"""Revocable per-device authentication; no raw credentials in persistent storage."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import stat
from collections import deque
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import monotonic, time
from uuid import uuid4
from typing import Callable

from fastapi import HTTPException

from . import audit as audit_log
from .local_account import LocalAccount, store_local_account
from .prompt_library import PROMPT_TABLE
from .passwords import normalize_username, verify_password, replacement_password_hash

SESSION_SECONDS = 8 * 3600
REMEMBER_SECONDS = 30 * 24 * 3600
ROLES = {
    "read": frozenset({"read"}),
    "message": frozenset({"read", "message"}),
    "interactive": frozenset({"read", "message", "approve"}),
    "owner": frozenset({"read", "message", "approve", "manage", "model", "delete", "devices"}),
}


@dataclass(frozen=True)
class Identity:
    device_id: str
    role: str
    auth_method: str = "legacy"
    unix_uid: int | None = None
    unix_user: str | None = None
    username: str | None = None

    def permits(self, permission: str) -> bool:
        return permission in ROLES.get(self.role, ())


class Auth:
    def __init__(
        self,
        password: str,
        db_path: Path | None = None,
        *,
        mode: str = "token",
        account: LocalAccount | None = None,
        audit_policy: audit_log.AuditPolicy | None = None,
    ):
        self.password = password
        self.mode = mode
        self.account = account
        if mode == "password" and account is None:
            raise ValueError("Initialize the local Web account first.")
        self.ssh_principal: Callable[[], tuple[int, str] | None] = lambda: None
        self.db_path = db_path
        self.sessions: dict[str, tuple[float, str]] = {}
        self.failed: deque[float] = deque()
        self.request_limits: dict[str, deque[float]] = {}
        self.pairings: dict[str, tuple[float, str, str]] = {}
        self.lock = RLock()
        self.memory = None
        if db_path is not None:
            if not db_path.exists():
                fd = os.open(db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            mode = db_path.lstat().st_mode
            if not stat.S_ISREG(mode) or stat.S_IMODE(mode) & 0o077:
                raise ValueError("Session database must be a private regular file (0600).")
        else:
            self.memory = sqlite3.connect(":memory:", check_same_thread=False)
        with self.db() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS remembered (digest TEXT PRIMARY KEY, expires REAL NOT NULL)"
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(remembered)")}
            if "device" not in cols:
                conn.execute("ALTER TABLE remembered ADD COLUMN device TEXT")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, label TEXT NOT NULL, role TEXT NOT NULL, created REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)"
            )
            columns = {r[1] for r in conn.execute("PRAGMA table_info(devices)")}
            if "auth_method" not in columns:
                conn.execute("ALTER TABLE devices ADD COLUMN auth_method TEXT NOT NULL DEFAULT 'legacy'")
            if "unix_uid" not in columns:
                conn.execute("ALTER TABLE devices ADD COLUMN unix_uid INTEGER")
            if "unix_user" not in columns:
                conn.execute("ALTER TABLE devices ADD COLUMN unix_user TEXT")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, at REAL NOT NULL, device TEXT, action TEXT NOT NULL, object TEXT, outcome TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, device TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL, updated REAL NOT NULL)"
            )
            if "resource_id" not in {r[1] for r in conn.execute("PRAGMA table_info(operations)")}:
                conn.execute("ALTER TABLE operations ADD COLUMN resource_id TEXT")
            conn.execute("CREATE TABLE IF NOT EXISTS rc_metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            self.sync_generation(conn)
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)")
            conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES (1)")
            conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES (2)")
            conn.execute(PROMPT_TABLE)
            conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES (3)")
            if "action" not in {r[1] for r in conn.execute("PRAGMA table_info(operations)")}:
                conn.execute("ALTER TABLE operations ADD COLUMN action TEXT NOT NULL DEFAULT 'operation'")
            for event, condition in (("INSERT", ""), ("UPDATE OF state", "WHEN OLD.state != NEW.state")):
                conn.execute(f"""CREATE TRIGGER IF NOT EXISTS audit_operation_{event.split()[0].lower()}
                    AFTER {event} ON operations {condition} BEGIN
                    INSERT INTO audit(at,device,action,object,outcome)
                    VALUES(NEW.updated,NEW.device,NEW.action,NEW.id,NEW.state);
                END""")
            conn.execute("INSERT OR IGNORE INTO schema_migrations VALUES (4)")
            if not conn.execute("SELECT 1 FROM schema_migrations WHERE version=5").fetchone():
                for sql in audit_log.migration("at"):
                    conn.execute(sql)
                conn.execute("INSERT INTO schema_migrations VALUES (5)")
            if audit_policy is not None:
                audit_log.configure(conn, "at", audit_policy)
            # Never replay in-flight operations after a service restart.
            conn.execute(
                "UPDATE operations SET state='unknown',updated=? WHERE state IN ('submitting','awaiting_confirmation')",
                (time(),),
            )

    @property
    def must_change_password(self):
        return bool(self.mode == "password" and self.account and self.account.must_change_password)

    def credential_generation(self):
        material = "credential-generation"
        if self.mode == "password":
            material += ":" + self.account.username + ":" + self.account.password_hash
            # Preserve previously issued account sessions across this upgrade.
            if self.account.must_change_password:
                material += ":initial"
        return self.digest(material, "auth")

    def sync_generation(self, conn):
        generation = self.credential_generation()
        previous = conn.execute("SELECT value FROM rc_metadata WHERE key='credential_generation'").fetchone()
        if previous and previous[0] != generation:
            conn.execute("DELETE FROM remembered")
            conn.execute("UPDATE devices SET revoked=1")
            self.sessions.clear()
            self.pairings.clear()
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='push_subscriptions'").fetchone():
                conn.execute("DELETE FROM push_subscriptions")
        conn.execute(
            "INSERT INTO rc_metadata VALUES ('credential_generation',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (generation,),
        )

    @contextmanager
    def db(self):
        with self.lock:
            if self.memory is not None:
                with self.memory:
                    yield self.memory
            else:
                with closing(sqlite3.connect(self.db_path, timeout=2)) as conn, conn:
                    yield conn

    def close(self) -> None:
        if self.memory is not None:
            self.memory.close()
            self.memory = None

    def digest(self, token: str, purpose: str = "session") -> str:
        return hmac.new(
            self.password.encode(), f"codex-rc:{purpose}:".encode() + token.encode(), hashlib.sha256
        ).hexdigest()

    def audit(self, device: str | None, action: str, outcome: str, object_id: str | None = None) -> None:
        with self.db() as conn:
            conn.execute(
                "INSERT INTO audit(at,device,action,object,outcome) VALUES (?,?,?,?,?)",
                (time(), device, action, object_id, outcome),
            )

    def _device(
        self,
        conn,
        role: str,
        label: str,
        method: str = "access_token",
        principal: tuple[int, str] | None = None,
    ) -> str:
        ident = str(uuid4())
        uid, user = principal or (None, None)
        conn.execute(
            "INSERT INTO devices(id,label,role,created,auth_method,unix_uid,unix_user) VALUES (?,?,?,?,?,?,?)",
            (ident, label[:80], role, time(), method, uid, user),
        )
        return ident

    def _identity_for_device(self, conn, device: str) -> Identity | None:
        row = conn.execute(
            "SELECT role,auth_method,unix_uid,unix_user FROM devices WHERE id=? AND revoked=0", (device,)
        ).fetchone()
        if not row or row[0] not in ROLES:
            return None
        if (self.mode == "ssh") != (row[1] == "ssh"):
            return None
        if self.mode == "password" and row[1] != "password":
            return None
        if self.mode == "token" and row[1] == "password":
            return None
        if row[1] == "ssh":
            principal = self.ssh_principal()
            if principal is None or principal != (row[2], row[3]) or row[2] == 0:
                return None
        return Identity(device, *row)

    def identity(self, token: str | None) -> Identity | None:
        if not token or len(token) > 512:
            return None
        digest = self.digest(token)
        with self.db() as conn:
            generation = conn.execute(
                "SELECT value FROM rc_metadata WHERE key='credential_generation'"
            ).fetchone()
            if not generation or generation[0] != self.credential_generation():
                return None
            entry = self.sessions.get(digest)
            if entry and entry[0] > monotonic():
                device = entry[1]
            else:
                self.sessions.pop(digest, None)
                row = conn.execute(
                    "SELECT expires,device FROM remembered WHERE digest=?", (digest,)
                ).fetchone()
                if row is None or row[0] <= time():
                    return None
                device = row[1]
                if device is None:  # Migrate only an existing, successfully authenticated legacy cookie.
                    if self.mode == "ssh":
                        return None
                    device = self._device(conn, "owner", "Existing remembered device")
                    conn.execute("UPDATE remembered SET device=? WHERE digest=?", (device, digest))
            return self._identity_for_device(conn, device)

    def valid(self, token: str | None) -> bool:
        return not self.must_change_password and self.identity(token) is not None

    def limit(self, identity: Identity) -> None:
        now = monotonic()
        queue = self.request_limits.setdefault(identity.device_id, deque())
        while queue and queue[0] < now - 60:
            queue.popleft()
        if len(queue) >= 600:
            raise HTTPException(429, "请求频率过高，请稍候。")
        queue.append(now)
        if len(self.request_limits) > 256:
            self.request_limits = {k: v for k, v in self.request_limits.items() if v and v[-1] >= now - 60}

    def _check_attempts(self) -> None:
        now = monotonic()
        while self.failed and self.failed[0] < now - 60:
            self.failed.popleft()
        if len(self.failed) >= 10:
            raise HTTPException(429, "登录尝试过多，请一分钟后重试。")

    def _issue(
        self,
        role: str,
        label: str,
        remember: bool,
        method: str = "access_token",
        principal: tuple[int, str] | None = None,
    ) -> str:
        token = secrets.token_urlsafe(32)
        digest = self.digest(token)
        with self.db() as conn:
            conn.execute("DELETE FROM remembered WHERE expires<=?", (time(),))
            # Bound the device registry as well as credentials. Revoked/inactive records may be removed.
            active = {v[1] for v in self.sessions.values() if v[0] > monotonic()}
            active.update(
                r[0] for r in conn.execute("SELECT device FROM remembered WHERE device IS NOT NULL")
            )
            if len(active) >= 128:
                raise HTTPException(429, "可信设备数量已达上限，请撤销不使用的设备。")
            for row in conn.execute(
                "SELECT id FROM devices ORDER BY created DESC LIMIT -1 OFFSET 128"
            ).fetchall():
                if row[0] not in active:
                    conn.execute("DELETE FROM devices WHERE id=?", row)
            persistent = remember and self.db_path is not None
            if persistent and conn.execute("SELECT COUNT(*) FROM remembered").fetchone()[0] >= 64:
                raise HTTPException(429, "记住登录的设备已达上限，请先在可信设备中撤销旧设备。")
            device = self._device(conn, role, label, method, principal)
            if persistent:
                now = time()
                conn.execute(
                    "INSERT INTO remembered(digest,expires,device) VALUES (?,?,?)",
                    (digest, now + REMEMBER_SECONDS, device),
                )
            else:
                self.sessions = {k: v for k, v in self.sessions.items() if v[0] > monotonic()}
                if len(self.sessions) >= 64:
                    self.sessions.pop(min(self.sessions, key=lambda k: self.sessions[k][0]), None)
                self.sessions[digest] = (
                    monotonic() + (REMEMBER_SECONDS if remember else SESSION_SECONDS),
                    device,
                )
        self.audit(device, "ssh.login" if method == "ssh" else "login", "success")
        return token

    def login(
        self, password: str, remember: bool = False, label: str = "Browser", *, username: str | None = None
    ) -> str:
        if self.mode == "ssh":
            raise HTTPException(403, "当前仅允许 SSH 认证。")
        if self.mode == "password":
            # Reserve an attempt before the expensive password verification.
            with self.lock:
                self._check_attempts()
                self.failed.append(monotonic())
                account = self.account
            try:
                name = normalize_username(username or "")
            except ValueError:
                name = ""
            valid = verify_password(password, account.password_hash)
            if not valid or not secrets.compare_digest(name.encode(), account.username.encode()):
                self.audit(None, "login", "rejected")
                raise HTTPException(401, "用户名或密码不正确。")
            with self.lock:
                if self.account != account:
                    raise HTTPException(409, "账号密码已变化，请重新登录。")
                with self.db() as conn:
                    self.sync_generation(conn)
                self.failed.clear()
                return self._issue("owner", label, remember, "password")
        self._check_attempts()
        if not secrets.compare_digest(password.encode(), self.password.encode()):
            self.failed.append(monotonic())
            self.audit(None, "login", "rejected")
            raise HTTPException(401, "访问口令不正确。")
        self.failed.clear()
        return self._issue("owner", label, remember)

    def change_password(
        self,
        identity: Identity,
        current: str,
        replacement: str,
        remember: bool,
        path: Path,
        token: str | None,
    ):
        if self.mode != "password" or not identity.permits("devices"):
            raise HTTPException(403, "当前登录方式不可修改密码。")
        with self.lock:
            self._check_attempts()
            self.failed.append(monotonic())
            account = self.account
        if not verify_password(current, account.password_hash):
            self.audit(identity.device_id, "password.change", "rejected")
            raise HTTPException(403, "当前密码不正确。")
        try:
            encoded = replacement_password_hash(account.username, current, replacement)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with self.lock:
            if self.account != account:
                raise HTTPException(409, "账号密码已变化，请重新登录。")
            if self.identity(token) != identity:
                raise HTTPException(401, "登录已失效。")
            next_account = LocalAccount(account.username, encoded)
            store_local_account(path, next_account)
            self.account = next_account
            with self.db() as conn:
                self.sync_generation(conn)
            self.failed.clear()
            self.audit(identity.device_id, "password.change", "success")
            return self._issue("owner", "Browser", remember, "password")

    def create_pairing(self, owner: Identity, role: str, label: str) -> str:
        if (
            self.mode != "token"
            or not owner.permits("devices")
            or role not in {"read", "message", "interactive"}
        ):
            raise HTTPException(403, "设备权限不允许。")
        self.pairings = {k: v for k, v in self.pairings.items() if v[0] > monotonic()}
        if len(self.pairings) >= 16:
            raise HTTPException(429, "待配对请求过多。")
        code = secrets.token_urlsafe(24)
        self.pairings[self.digest(code, "pairing")] = (monotonic() + 300, role, label[:80])
        self.audit(owner.device_id, "pairing.create", "success")
        return code

    def redeem(self, code: str, remember: bool) -> str:
        if self.mode != "token":
            raise HTTPException(403, "当前登录方式不支持设备配对码。")
        self._check_attempts()
        entry = self.pairings.pop(self.digest(code, "pairing"), None)
        if not entry or entry[0] <= monotonic():
            self.failed.append(monotonic())
            raise HTTPException(401, "配对码无效或已过期。")
        self.failed.clear()
        return self._issue(entry[1], entry[2], remember, "pairing")

    def issue_ssh(self) -> str:
        principal = self.ssh_principal()
        if self.mode != "ssh" or principal is None or principal[0] == 0:
            raise HTTPException(403, "SSH 本机身份无法核验。")
        return self._issue("owner", "SSH browser", False, "ssh", principal)

    def devices(self) -> list[dict]:
        with self.db() as conn:
            return [
                dict(
                    id=r[0],
                    label=r[1],
                    role=r[2],
                    createdAt=r[3],
                    authMethod=r[4],
                    linuxUid=r[5],
                    linuxUser=r[6],
                )
                for r in conn.execute(
                    "SELECT id,label,role,created,auth_method,unix_uid,unix_user FROM devices WHERE revoked=0 AND (auth_method='ssh')=? ORDER BY created DESC LIMIT 100",
                    (self.mode == "ssh",),
                )
            ]

    def device_active(self, device: str) -> bool:
        with self.db() as conn:
            if self._identity_for_device(conn, device) is None:
                return False
            return any(
                d == device and expires > monotonic() for expires, d in self.sessions.values()
            ) or bool(
                conn.execute(
                    "SELECT 1 FROM remembered WHERE device=? AND expires>?", (device, time())
                ).fetchone()
            )

    def revoke(self, device: str, by: str | None = None) -> None:
        with self.db() as conn:
            conn.execute("UPDATE devices SET revoked=1 WHERE id=?", (device,))
            conn.execute("DELETE FROM remembered WHERE device=?", (device,))
            self.sessions = {k: v for k, v in self.sessions.items() if v[1] != device}
        self.audit(by or device, "device.revoke", "success", device)

    def logout(self, token: str | None) -> None:
        if not token or len(token) > 512:
            return
        with self.lock:
            ident = self.identity(token)
            digest = self.digest(token)
            self.sessions.pop(digest, None)
            with self.db() as conn:
                conn.execute("DELETE FROM remembered WHERE digest=?", (digest,))
        if ident:
            self.audit(ident.device_id, "logout", "success")
