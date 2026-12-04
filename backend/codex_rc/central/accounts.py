"""Administrator-issued, single-use invitations and account recovery."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import sqlite3
from time import time
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from ..passwords import normalize_username, replacement_password_hash, verify_password
from ..schemas import AcceptedResponse
from .registry import TargetRegistry
from .schemas import StrictBody, UserView

Purpose = Literal["invite", "recovery"]


class TicketBody(StrictBody):
    username: str = Field(min_length=3, max_length=40)
    purpose: Purpose


class ConsumeTicket(TicketBody):
    code: SecretStr = Field(min_length=32, max_length=128)
    password: SecretStr = Field(min_length=12, max_length=256)


class TicketView(TicketBody):
    id: str
    expiresAt: float


class IssuedTicket(TicketView):
    code: str


class TicketList(BaseModel):
    items: list[TicketView]


class GeneratedUserBody(StrictBody):
    username: str = Field(min_length=3, max_length=40)


class GeneratedUser(BaseModel):
    user: UserView
    initialPassword: str


class DeviceName(StrictBody):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")


def install_account_routes(app, repo, auth, config, require):
    def canonical(value):
        try:
            return normalize_username(value)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    def digest(kind, code):
        return hmac.new(
            config.session_key, f"codex-rc:account:{kind}:{code}".encode(), hashlib.sha256
        ).hexdigest()

    def lookup(db, name, kind, proof):
        row = db.execute(
            """SELECT t.*,u.password_hash FROM account_tickets t
               JOIN users a ON a.id=t.issuer AND a.enabled=1 AND a.platform_role='admin'
               LEFT JOIN users u ON u.id=t.subject AND u.enabled=1
               WHERE t.username=? AND t.kind=? AND t.digest=? AND t.expires>?
               AND (t.kind='invite' OR (u.username=t.username AND u.platform_role='user'))""",
            (name, kind, proof, time()),
        ).fetchone()
        if row is None:
            raise HTTPException(403, "一次性凭据无效或已过期。")
        return row

    @app.get("/api/v2/admin/account-tickets", response_model=TicketList)
    async def tickets(request: Request):
        actor = require(request, admin=True)
        with repo.db() as db:
            rows = db.execute(
                "SELECT id,username,kind AS purpose,expires AS expiresAt FROM account_tickets WHERE issuer=? AND expires>? ORDER BY expires",
                (actor.user_id, time()),
            )
            return {"items": [dict(row) for row in rows]}

    @app.post("/api/v2/admin/account-tickets", response_model=IssuedTicket, status_code=201)
    async def issue(body: TicketBody, request: Request):
        actor = require(request, admin=True, recent=True)
        name = canonical(body.username)
        code, ident = secrets.token_urlsafe(32), str(uuid4())
        expires = time() + (86400 if body.purpose == "invite" else 900)
        with repo.db(write=True) as db:
            repo.require_admin(db, actor)
            db.execute("DELETE FROM account_tickets WHERE expires<=?", (time(),))
            user = db.execute(
                "SELECT id,enabled,platform_role FROM users WHERE username=?", (name,)
            ).fetchone()
            if body.purpose == "invite" and user:
                raise HTTPException(409, "用户名已存在。")
            if body.purpose == "recovery" and (
                not user or not user["enabled"] or user["platform_role"] != "user"
            ):
                raise HTTPException(409, "仅可恢复已启用的普通账号。")
            if db.execute(
                "SELECT 1 FROM account_tickets WHERE kind=? AND username=?", (body.purpose, name)
            ).fetchone():
                raise HTTPException(409, "该账号已有待使用凭据，请先撤销或等待过期。")
            if db.execute("SELECT COUNT(*) FROM account_tickets").fetchone()[0] >= 1000:
                raise HTTPException(409, "待使用凭据已达上限。")
            db.execute(
                "INSERT INTO account_tickets VALUES(?,?,?,?,?,?,?)",
                (
                    ident,
                    body.purpose,
                    name,
                    user["id"] if user else None,
                    actor.user_id,
                    digest(body.purpose, code),
                    expires,
                ),
            )
            repo.audit_event(db, actor, f"account.{body.purpose}.issue", "success", ident)
        return dict(id=ident, username=name, purpose=body.purpose, expiresAt=expires, code=code)

    @app.delete("/api/v2/admin/account-tickets/{ticket_id}", response_model=AcceptedResponse)
    async def revoke(ticket_id: str, request: Request):
        actor = require(request, admin=True, recent=True)
        with repo.db(write=True) as db:
            repo.require_admin(db, actor)
            row = db.execute(
                "DELETE FROM account_tickets WHERE id=? AND issuer=? RETURNING kind",
                (ticket_id, actor.user_id),
            ).fetchone()
            if not row:
                raise HTTPException(404, "一次性凭据不可用。")
            repo.audit_event(db, actor, f"account.{row[0]}.revoke", "success", ticket_id)
        return {"accepted": True}

    @app.post("/api/v2/auth/account-tickets/consume", response_model=AcceptedResponse)
    async def consume(body: ConsumeTicket, request: Request):
        name = canonical(body.username)
        auth.limit_login(name, request.client.host if request.client else "local")
        proof = digest(body.purpose, body.code.get_secret_value())
        password = body.password.get_secret_value()
        async with auth.kdf_slots:
            with repo.db() as db:
                row = lookup(db, name, body.purpose, proof)
            if row["password_hash"] and await asyncio.to_thread(
                verify_password, password, row["password_hash"]
            ):
                raise HTTPException(422, "新密码不能与当前密码相同。")
            try:
                encoded = await asyncio.to_thread(replacement_password_hash, name, "", password)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            with repo.db(write=True) as db:
                row = lookup(db, name, body.purpose, proof)
                if body.purpose == "invite":
                    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1000:
                        raise HTTPException(409, "用户数量已达上限。")
                    subject = repo.insert_user(db, name, encoded, "user")["id"]
                else:
                    subject = row["subject"]
                    db.execute(
                        "UPDATE users SET password_hash=?,must_change_password=0 WHERE id=?",
                        (encoded, subject),
                    )
                    db.execute(
                        "UPDATE devices SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                        (time(), subject),
                    )
                    db.execute("DELETE FROM web_sessions WHERE user_id=?", (subject,))
                db.execute("DELETE FROM account_tickets WHERE id=?", (row["id"],))
                repo.audit_event(db, None, f"account.{body.purpose}.consume", "success", subject)
        return {"accepted": True}

    @app.post("/api/v2/admin/users/generated", response_model=GeneratedUser, status_code=201)
    async def generated(body: GeneratedUserBody, request: Request):
        actor = require(request, admin=True, recent=True)
        password = secrets.token_urlsafe(24)
        try:
            user = await auth.new_user(canonical(body.username), password, actor)
        except sqlite3.IntegrityError:
            raise HTTPException(409, "用户名已存在。") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return {"user": user, "initialPassword": password}

    @app.patch("/api/v2/devices/{device_id}", response_model=AcceptedResponse)
    async def rename_device(device_id: str, body: DeviceName, request: Request):
        actor = require(request)
        name = body.name.strip()
        if not name:
            raise HTTPException(422, "设备名称不能为空。")
        with repo.db(write=True) as db:
            TargetRegistry.require_active(db, actor)
            if not db.execute(
                "UPDATE devices SET label=? WHERE id=? AND user_id=? AND revoked_at IS NULL",
                (name, device_id, actor.user_id),
            ).rowcount:
                raise HTTPException(404, "设备不可用。")
        return {"accepted": True}
