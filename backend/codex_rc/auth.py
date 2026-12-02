"""Local authentication with optional revocable, persistent remembered sessions."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import stat
from collections import deque
from contextlib import closing, contextmanager
from pathlib import Path
from time import monotonic, time

from fastapi import HTTPException

SESSION_SECONDS = 8 * 3600
REMEMBER_SECONDS = 30 * 24 * 3600


class Auth:
    def __init__(self, password: str, db_path: Path | None = None):
        self.password = password
        self.db_path = db_path
        self.sessions: dict[str, float] = {}
        self.failed: deque[float] = deque()
        if db_path is not None:
            if not db_path.exists():
                fd = os.open(db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            mode = db_path.lstat().st_mode
            if not stat.S_ISREG(mode) or stat.S_IMODE(mode) & 0o077:
                raise ValueError("Remembered session database must be a private regular file (0600).")
            with self.db() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS remembered (digest TEXT PRIMARY KEY, expires REAL NOT NULL)")

    @contextmanager
    def db(self):
        assert self.db_path is not None
        with closing(sqlite3.connect(self.db_path, timeout=2)) as conn, conn:
            yield conn

    def digest(self, token: str) -> str:
        # Rotating the access key invalidates old remembered credentials. Never store the raw cookie.
        return hmac.new(self.password.encode(), b"codex-rc:session:" + token.encode(), hashlib.sha256).hexdigest()

    def valid(self, token: str | None) -> bool:
        if not token or len(token) > 512:
            return False
        expires = self.sessions.get(token, 0)
        if expires > monotonic():
            return True
        self.sessions.pop(token, None)
        if self.db_path is not None:
            with self.db() as conn:
                row = conn.execute("SELECT expires FROM remembered WHERE digest=?", (self.digest(token),)).fetchone()
            return row is not None and row[0] > time()
        return False

    def login(self, password: str, remember: bool = False) -> str:
        now = monotonic()
        while self.failed and self.failed[0] < now - 60:
            self.failed.popleft()
        if len(self.failed) >= 10:
            raise HTTPException(429, "登录尝试过多，请一分钟后重试。")
        if not secrets.compare_digest(password.encode(), self.password.encode()):
            self.failed.append(now)
            raise HTTPException(401, "访问口令不正确。")
        self.failed.clear()
        token = secrets.token_urlsafe(32)
        if remember and self.db_path is not None:
            now_wall = time()
            with self.db() as conn:
                conn.execute("DELETE FROM remembered WHERE expires<=?", (now_wall,))
                conn.execute("DELETE FROM remembered WHERE digest IN (SELECT digest FROM remembered ORDER BY expires DESC LIMIT -1 OFFSET 63)")
                conn.execute("INSERT INTO remembered(digest,expires) VALUES (?,?)", (self.digest(token), now_wall + REMEMBER_SECONDS))
        else:
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            if len(self.sessions) >= 64:
                self.sessions.pop(min(self.sessions, key=self.sessions.get), None)
            self.sessions[token] = now + (REMEMBER_SECONDS if remember else SESSION_SECONDS)
        return token

    def logout(self, token: str | None) -> None:
        if not token or len(token) > 512:
            return
        self.sessions.pop(token, None)
        if self.db_path is not None:
            with self.db() as conn:
                conn.execute("DELETE FROM remembered WHERE digest=?", (self.digest(token),))
