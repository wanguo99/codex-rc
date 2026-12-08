"""Central account enrollment, password replacement and recovery."""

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

from ..passwords import hash_password, normalize_username, replacement_password_hash, verify_password
from ..schemas import AcceptedResponse
from .registry import TargetRegistry
from .repository import revoke_user_devices
from .schemas import StrictBody, UserView

Purpose = Literal["invite", "recovery"]
RecoveryMethod = Literal["code", "question", "both"]
RecoveryQuestion = Literal["imaginary-place", "imaginary-character", "personal-phrase"]


class TicketBody(StrictBody):
    username: str = Field(min_length=3, max_length=40)
    purpose: Purpose


class IssueTicketBody(TicketBody):
    expiresInSeconds: int | None = Field(default=None, strict=True, ge=300, le=30 * 86400)


class OpenInvitationBody(StrictBody):
    expiresInSeconds: int | None = Field(default=None, strict=True, ge=300, le=30 * 86400)


class OpenInvitationView(BaseModel):
    id: str
    expiresAt: float


class IssuedOpenInvitation(OpenInvitationView):
    code: str


class OpenInvitationList(BaseModel):
    items: list[OpenInvitationView]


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
    platformRole: Literal["admin", "user"] = "user"


class GeneratedUser(BaseModel):
    user: UserView
    initialPassword: str


class DeviceName(StrictBody):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")


class TemporaryPassword(StrictBody):
    password: SecretStr = Field(min_length=12, max_length=256)


class RegisterAccount(TemporaryPassword):
    username: str = Field(min_length=3, max_length=40)


class RecoverySettings(StrictBody):
    method: RecoveryMethod | None = None
    question: RecoveryQuestion | None = None


class ConfigureRecovery(StrictBody):
    method: RecoveryMethod
    question: RecoveryQuestion | None = None
    answer: SecretStr | None = Field(default=None, min_length=20, max_length=256)


class RecoveryConfigured(RecoverySettings):
    code: str | None = None


class SelfRecovery(RegisterAccount):
    code: SecretStr | None = Field(default=None, min_length=32, max_length=128)
    question: RecoveryQuestion | None = None
    answer: SecretStr | None = Field(default=None, min_length=20, max_length=256)


def recovery_settings(row):
    if row is None:
        return RecoverySettings()
    return RecoverySettings(
        method="both"
        if row["code_digest"] and row["question"]
        else "question"
        if row["question"]
        else "code",
        question=row["question"],
    )


def client_host(request):
    return request.client.host if request.client else "local"


def credential_error():
    return HTTPException(403, "找回凭据不正确、已失效或未设置。")


async def encode_password(name, password, current_hash=None):
    if current_hash and await asyncio.to_thread(verify_password, password, current_hash):
        raise HTTPException(422, "新密码不能与当前密码相同。")
    try:
        return await asyncio.to_thread(replacement_password_hash, name, "", password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def replace_password(db, subject, encoded, *, temporary=False):
    db.execute("DELETE FROM account_recovery WHERE user_id=?", (subject,))
    db.execute(
        "UPDATE users SET password_hash=?,must_change_password=? WHERE id=?",
        (encoded, int(temporary), subject),
    )
    revoke_user_devices(db, subject)


def install_account_routes(app, repo, auth, config, require, stop_user):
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
               WHERE (t.username=? OR (t.kind='invite' AND t.username='!o:' || t.id))
               AND t.kind=? AND t.digest=? AND t.expires>?
               AND (t.kind='invite' OR (u.username=t.username AND u.platform_role='user'))""",
            (name, kind, proof, time()),
        ).fetchone()
        if row is None:
            raise HTTPException(403, "一次性凭据无效或已过期。")
        return row

    @app.post("/api/v2/auth/register", response_model=RecoveryConfigured, status_code=201)
    async def register(body: RegisterAccount, request: Request):
        if not config.public_registration:
            raise HTTPException(404, "自助注册未开放。")
        name = canonical(body.username)
        auth.limit_registration(client_host(request))
        async with auth.kdf_slots:
            encoded = await encode_password(name, body.password.get_secret_value())
        code = secrets.token_urlsafe(32)
        with repo.db(write=True) as db:
            if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1000:
                raise HTTPException(409, "用户数量已达上限。")
            if db.execute(
                """SELECT 1 FROM users WHERE username=? UNION ALL
                SELECT 1 FROM account_tickets WHERE kind='invite' AND username=? AND expires>? LIMIT 1""",
                (name, name, time()),
            ).fetchone():
                raise HTTPException(409, "此用户名不可用。")
            user = repo.insert_user(db, name, encoded, "user")
            db.execute(
                "INSERT INTO account_recovery (user_id,code_digest) VALUES(?,?)",
                (user["id"], digest("self-recovery", code)),
            )
            repo.audit_event(db, None, "account.register", "success", user["id"])
        return RecoveryConfigured(method="code", code=code)

    @app.get("/api/v2/auth/recovery-settings", response_model=RecoverySettings)
    async def read_recovery(request: Request):
        actor = require(request)
        with repo.db() as db:
            row = db.execute("SELECT * FROM account_recovery WHERE user_id=?", (actor.user_id,)).fetchone()
        return recovery_settings(row)

    @app.post("/api/v2/auth/recovery-settings", response_model=RecoveryConfigured)
    async def configure_recovery(body: ConfigureRecovery, request: Request):
        actor = require(request, recent=True)
        if body.method == "question" and actor.platform_role == "admin":
            raise HTTPException(422, "管理员凭据必须包括恢复码。")
        needs_question = body.method != "code"
        if needs_question != bool(body.question) or needs_question != bool(body.answer):
            raise HTTPException(422, "请填写所选找回方式要求的凭据。")
        prior = repo.login_record(actor.username)
        if not prior or prior["id"] != actor.user_id:
            raise PermissionError("Web authorization changed")
        answer_hash = None
        if needs_question:
            answer = body.answer.get_secret_value().strip()
            async with auth.kdf_slots:
                if await asyncio.to_thread(verify_password, answer, prior["password_hash"]):
                    raise HTTPException(422, "找回答案不能与当前密码相同。")
                try:
                    answer_hash = await asyncio.to_thread(hash_password, answer, minimum=20)
                except ValueError:
                    raise HTTPException(422, "找回答案须为 20–256 字符的私密短语。") from None
        code = secrets.token_urlsafe(32) if body.method != "question" else None
        with repo.db(write=True) as db:
            TargetRegistry.require_active(db, actor, recent=True)
            current = db.execute(
                "SELECT password_hash,platform_role FROM users WHERE id=?", (actor.user_id,)
            ).fetchone()
            if current["password_hash"] != prior["password_hash"] or (
                current["platform_role"] == "admin" and body.method == "question"
            ):
                raise PermissionError("Web authorization changed")
            db.execute(
                """INSERT INTO account_recovery VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                code_digest=excluded.code_digest, question=excluded.question, answer_hash=excluded.answer_hash""",
                (actor.user_id, digest("self-recovery", code) if code else None, body.question, answer_hash),
            )
            repo.audit_event(db, actor, "account.recovery.configure", "success", actor.user_id)
        return RecoveryConfigured(method=body.method, question=body.question, code=code)

    @app.post("/api/v2/auth/recover", response_model=AcceptedResponse)
    async def recover(body: SelfRecovery, request: Request):
        name = canonical(body.username)
        auth.limit_recovery(name, client_host(request))
        code_digest = digest("self-recovery", body.code.get_secret_value()) if body.code else None
        answer = body.answer.get_secret_value().strip() if body.answer else None
        password = body.password.get_secret_value()
        query = """SELECT r.*,u.platform_role,u.password_hash FROM account_recovery r
                   JOIN users u ON u.id=r.user_id WHERE u.enabled=1 AND u.username=?"""
        async with auth.kdf_slots:
            with repo.db() as db:
                row = db.execute(query, (name,)).fetchone()
            if code_digest and (
                not row or not row["code_digest"] or not hmac.compare_digest(row["code_digest"], code_digest)
            ):
                raise credential_error()
            question_matches = bool(row and row["question"] and row["question"] == body.question)
            if answer is not None:
                answer_hash = row["answer_hash"] if question_matches else auth.dummy
                correct_answer = await asyncio.to_thread(verify_password, answer, answer_hash)
                if not question_matches or not correct_answer:
                    raise credential_error()
                if password.strip() == answer:
                    raise HTTPException(422, "新密码不能与找回答案相同。")
            if (
                not row
                or bool(row["code_digest"]) != bool(code_digest)
                or bool(row["question"]) != (answer is not None)
                or row["question"] != body.question
                or (row["platform_role"] == "admin" and not code_digest)
            ):
                raise credential_error()
            encoded = await encode_password(name, password, row["password_hash"])
            with repo.db(write=True) as db:
                if db.execute(query, (name,)).fetchone() != row:
                    raise credential_error()
                subject = row["user_id"]
                replace_password(db, subject, encoded)
                repo.audit_event(db, None, "account.recovery.reset", "success", subject)
        await stop_user(subject)
        return {"accepted": True}

    @app.post("/api/v2/admin/users/{user_id}/temporary-password", response_model=AcceptedResponse)
    async def temporary_password(user_id: str, body: TemporaryPassword, request: Request):
        actor = require(request, admin=True, recent=True)
        query = "SELECT username,password_hash,platform_role FROM users WHERE id=? AND enabled=1 AND departed_at IS NULL"
        with repo.db() as db:
            row = db.execute(query, (user_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "仅可重设已启用账号的密码。")
        async with auth.kdf_slots:
            encoded = await encode_password(
                row["username"], body.password.get_secret_value(), row["password_hash"]
            )
        with repo.db(write=True) as db:
            repo.require_admin(db, actor)
            if db.execute(query, (user_id,)).fetchone() != row:
                raise HTTPException(409, "账号状态已变化，请刷新后再试。")
            if row["platform_role"] == "admin":
                try:
                    repo.require_other_ready_admin(db, user_id)
                except ValueError as exc:
                    raise HTTPException(409, str(exc)) from None
                db.execute("DELETE FROM account_tickets WHERE issuer=?", (user_id,))
            replace_password(db, user_id, encoded, temporary=True)
            repo.audit_event(db, actor, "account.password.temporary", "success", user_id)
        await stop_user(user_id)
        return {"accepted": True}

    @app.get("/api/v2/admin/account-tickets", response_model=TicketList)
    async def tickets(request: Request):
        actor = require(request, admin=True)
        with repo.db() as db:
            rows = db.execute(
                """SELECT id,username,kind AS purpose,expires AS expiresAt FROM account_tickets
                WHERE issuer=? AND expires>? AND username!='!o:' || id ORDER BY expires""",
                (actor.user_id, time()),
            )
            return {"items": [dict(row) for row in rows]}

    def issue_ticket(actor, name, purpose, duration):
        code, ident = secrets.token_urlsafe(32), str(uuid4())
        # Canonical usernames can never contain '!'. A unique internal key permits
        # multiple open invitations with the existing NOT NULL/UNIQUE schema.
        reserved_name = name or "!o:" + ident
        expires = time() + duration
        with repo.db(write=True) as db:
            repo.require_admin(db, actor)
            db.execute("DELETE FROM account_tickets WHERE expires<=?", (time(),))
            user = db.execute(
                "SELECT id,enabled,platform_role FROM users WHERE username=?", (name,)
            ).fetchone()
            if purpose == "invite" and user:
                raise HTTPException(409, "用户名已存在。")
            if purpose == "recovery" and (not user or not user["enabled"] or user["platform_role"] != "user"):
                raise HTTPException(409, "仅可恢复已启用的普通账号。")
            if db.execute(
                "SELECT 1 FROM account_tickets WHERE kind=? AND username=?", (purpose, reserved_name)
            ).fetchone():
                raise HTTPException(409, "该账号已有待使用凭据，请先撤销或等待过期。")
            if db.execute("SELECT COUNT(*) FROM account_tickets").fetchone()[0] >= 1000:
                raise HTTPException(409, "待使用凭据已达上限。")
            db.execute(
                "INSERT INTO account_tickets VALUES(?,?,?,?,?,?,?)",
                (
                    ident,
                    purpose,
                    reserved_name,
                    user["id"] if user else None,
                    actor.user_id,
                    digest(purpose, code),
                    expires,
                ),
            )
            repo.audit_event(db, actor, f"account.{purpose}.issue", "success", ident)
        return dict(id=ident, username=name, purpose=purpose, expiresAt=expires, code=code)

    @app.post("/api/v2/admin/account-tickets", response_model=IssuedTicket, status_code=201)
    async def issue(body: IssueTicketBody, request: Request):
        actor = require(request, admin=True, recent=True)
        name = canonical(body.username)
        if body.purpose == "recovery" and body.expiresInSeconds is not None:
            raise HTTPException(422, "恢复码固定有效 15 分钟。")
        duration = (body.expiresInSeconds or 86400) if body.purpose == "invite" else 900
        return issue_ticket(actor, name, body.purpose, duration)

    @app.get("/api/v2/admin/open-invitations", response_model=OpenInvitationList)
    async def open_invitations(request: Request):
        actor = require(request, admin=True)
        with repo.db() as db:
            rows = db.execute(
                """SELECT id,expires AS expiresAt FROM account_tickets
                WHERE issuer=? AND expires>? AND kind='invite' AND username='!o:' || id ORDER BY expires""",
                (actor.user_id, time()),
            )
            return {"items": [dict(row) for row in rows]}

    @app.post("/api/v2/admin/open-invitations", response_model=IssuedOpenInvitation, status_code=201)
    async def issue_open_invitation(body: OpenInvitationBody, request: Request):
        actor = require(request, admin=True, recent=True)
        return issue_ticket(actor, "", "invite", body.expiresInSeconds or 86400)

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
        auth.limit_login(name, client_host(request))
        proof = digest(body.purpose, body.code.get_secret_value())
        password = body.password.get_secret_value()
        async with auth.kdf_slots:
            with repo.db() as db:
                row = lookup(db, name, body.purpose, proof)
            encoded = await encode_password(name, password, row["password_hash"])
            with repo.db(write=True) as db:
                if lookup(db, name, body.purpose, proof) != row:
                    raise HTTPException(403, "一次性凭据无效或已过期。")
                if body.purpose == "invite":
                    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1000:
                        raise HTTPException(409, "用户数量已达上限。")
                    # Do not consume an open invitation when the requested name
                    # belongs to an existing user or a different directed invitation.
                    if db.execute(
                        """SELECT 1 FROM users WHERE username=? UNION ALL
                        SELECT 1 FROM account_tickets WHERE kind='invite' AND username=?
                        AND id!=? AND expires>? LIMIT 1""",
                        (name, name, row["id"], time()),
                    ).fetchone():
                        raise HTTPException(409, "此用户名不可用，请选择其他用户名。")
                    subject = repo.insert_user(db, name, encoded, "user")["id"]
                else:
                    subject = row["subject"]
                    replace_password(db, subject, encoded)
                db.execute("DELETE FROM account_tickets WHERE id=?", (row["id"],))
                repo.audit_event(db, None, f"account.{body.purpose}.consume", "success", subject)
        if body.purpose == "recovery":
            await stop_user(subject)
        return {"accepted": True}

    @app.post("/api/v2/admin/users/generated", response_model=GeneratedUser, status_code=201)
    async def generated(body: GeneratedUserBody, request: Request):
        actor = require(request, admin=True, recent=True)
        password = secrets.token_urlsafe(24)
        try:
            user = await auth.new_user(canonical(body.username), password, actor, role=body.platformRole)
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
