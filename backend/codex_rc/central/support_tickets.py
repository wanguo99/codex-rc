"""Human support requests, isolated from Codex environments and session content."""

from typing import Literal, Annotated
from time import time
from uuid import UUID, uuid4

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints

from .registry import TargetRegistry
from .schemas import StrictBody

Category = Literal["account", "connection", "session", "feature", "other"]
Priority = Literal["low", "normal", "high", "urgent"]
Status = Literal["open", "in_progress", "resolved", "closed"]
Side = Literal["requester", "support"]
Action = Literal["claim", "resolve", "close", "reopen"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class SupportCreate(StrictBody):
    requestId: UUID
    title: Title
    description: Text
    category: Category = "other"
    priority: Priority = "normal"


class SupportReply(StrictBody):
    revision: int = Field(ge=1, strict=True)
    body: Text
    side: Side = "requester"


class SupportTransition(StrictBody):
    revision: int = Field(ge=1, strict=True)
    action: Action
    side: Side = "requester"


class SupportSummary(BaseModel):
    id: str
    number: int
    title: str
    category: Category
    priority: Priority
    status: Status
    requester: str
    handler: str | None
    revision: int
    createdAt: float
    updatedAt: float


class SupportDetail(SupportSummary):
    description: str


class SupportPage(BaseModel):
    items: list[SupportSummary]
    hasMore: bool


class SupportEvent(BaseModel):
    revision: int
    author: str
    side: Side
    kind: Literal["reply", "claim", "resolve", "close", "reopen"]
    body: str | None
    createdAt: float


class SupportHistory(BaseModel):
    items: list[SupportEvent]
    hasMore: bool


def install_support_routes(app, repo, require):
    # Revalidate the current Web identity and role inside every transaction.
    # Support authority extends only to explicitly submitted ticket content.
    def actor(conn, identity):
        TargetRegistry.require_active(conn, identity)
        user = conn.execute("SELECT platform_role FROM users WHERE id=?", (identity.user_id,)).fetchone()
        return user["platform_role"] == "admin"

    select = """SELECT t.*, r.username AS requester, h.username AS handler
        FROM support_tickets t JOIN users r ON r.id=t.requester_id
        LEFT JOIN users h ON h.id=t.handler_id"""

    def summary(row, *, detail=False):
        result = dict(
            id=row["id"],
            number=row["number"],
            title=row["title"],
            category=row["category"],
            priority=row["priority"],
            status=row["status"],
            requester=row["requester"],
            handler=row["handler"],
            revision=row["revision"],
            createdAt=row["created_at"],
            updatedAt=row["updated_at"],
        )
        if detail:
            result["description"] = row["description"]
        return result

    def lookup(conn, identity, ident, admin):
        row = conn.execute(select + " WHERE t.id=?", (str(ident),)).fetchone()
        if not row or (not admin and row["requester_id"] != identity.user_id):
            raise HTTPException(404, "工单不存在或无权访问。")
        return row

    def writer(row, identity, admin, side, revision):
        if side == "support":
            if not admin:
                raise HTTPException(403, "仅管理员可以处理工单。")
        elif row["requester_id"] != identity.user_id:
            raise HTTPException(403, "仅提交人可以补充工单。")
        if row["revision"] != revision:
            raise HTTPException(409, "工单已更新，请刷新后重试。")

    def record(conn, identity, row, side, kind, body=None, *, status=None, handler=None):
        revision = row["revision"] + 1
        now = time()
        conn.execute(
            """UPDATE support_tickets SET status=?,handler_id=?,revision=?,updated_at=? WHERE id=?""",
            (
                status if status is not None else row["status"],
                handler if status is not None else row["handler_id"],
                revision,
                now,
                row["id"],
            ),
        )
        conn.execute(
            "INSERT INTO support_ticket_events VALUES(?,?,?,?,?,?,?)",
            (row["id"], revision, identity.user_id, side, kind, body, now),
        )
        repo.audit_event(conn, identity, "support." + kind, "success", row["id"])

    @app.get("/api/v2/support/tickets", response_model=SupportPage)
    async def list_support_tickets(
        request: Request,
        scope: Literal["mine", "all"] = "mine",
        status: Status | None = None,
        priority: Priority | None = None,
        assigned: Literal["me", "unassigned"] | None = None,
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0, le=100000),
    ):
        identity = require(request)
        with repo.db() as conn:
            admin = actor(conn, identity)
            if scope == "all" and not admin:
                raise HTTPException(403, "仅管理员可以查看所有工单。")
            conditions, params = [], []
            if scope == "mine":
                conditions.append("t.requester_id=?")
                params.append(identity.user_id)
            if status:
                conditions.append("t.status=?")
                params.append(status)
            if priority:
                conditions.append("t.priority=?")
                params.append(priority)
            if assigned:
                if not admin or scope != "all":
                    raise HTTPException(403, "处理人筛选仅用于管理员工单处理。")
                if assigned == "me":
                    conditions.append("t.handler_id=?")
                    params.append(identity.user_id)
                else:
                    conditions.append("t.handler_id IS NULL")
            where = " WHERE " + " AND ".join(conditions) if conditions else ""
            rows = conn.execute(
                select + where + " ORDER BY t.updated_at DESC,t.number DESC LIMIT ? OFFSET ?",
                (*params, limit + 1, offset),
            ).fetchall()
            return {"items": [summary(row) for row in rows[:limit]], "hasMore": len(rows) > limit}

    @app.post("/api/v2/support/tickets", response_model=SupportDetail, status_code=201)
    async def create_support_ticket(body: SupportCreate, request: Request):
        identity = require(request)
        with repo.db(write=True) as conn:
            actor(conn, identity)
            previous = conn.execute(
                select + " WHERE t.requester_id=? AND t.request_id=?",
                (identity.user_id, str(body.requestId)),
            ).fetchone()
            fields = ("title", "description", "category", "priority")
            if previous:
                if any(previous[field] != getattr(body, field) for field in fields):
                    raise HTTPException(409, "提交标识已用于其他工单。")
                return summary(previous, detail=True)
            ident, now = str(uuid4()), time()
            conn.execute(
                """INSERT INTO support_tickets(id,requester_id,request_id,title,description,
                category,priority,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    ident,
                    identity.user_id,
                    str(body.requestId),
                    body.title,
                    body.description,
                    body.category,
                    body.priority,
                    now,
                    now,
                ),
            )
            repo.audit_event(conn, identity, "support.create", "success", ident)
            return summary(lookup(conn, identity, ident, False), detail=True)

    @app.get("/api/v2/support/tickets/{ticket_id}", response_model=SupportDetail)
    async def support_ticket(ticket_id: UUID, request: Request):
        identity = require(request)
        with repo.db() as conn:
            return summary(lookup(conn, identity, ticket_id, actor(conn, identity)), detail=True)

    @app.get("/api/v2/support/tickets/{ticket_id}/history", response_model=SupportHistory)
    async def support_history(
        ticket_id: UUID,
        request: Request,
        before: int | None = Query(None, ge=1),
        limit: int = Query(50, ge=1, le=100),
    ):
        identity = require(request)
        with repo.db() as conn:
            row = lookup(conn, identity, ticket_id, actor(conn, identity))
            rows = conn.execute(
                """SELECT e.*,u.username AS author FROM support_ticket_events e
                JOIN users u ON u.id=e.actor_id WHERE ticket_id=? AND revision<?
                ORDER BY revision DESC LIMIT ?""",
                (row["id"], before if before is not None else row["revision"] + 1, limit + 1),
            ).fetchall()
            return {
                "hasMore": len(rows) > limit,
                "items": [
                    dict(
                        revision=e["revision"],
                        author=e["author"],
                        side=e["side"],
                        kind=e["kind"],
                        body=e["body"],
                        createdAt=e["created_at"],
                    )
                    for e in reversed(rows[:limit])
                ],
            }

    @app.post("/api/v2/support/tickets/{ticket_id}/replies", response_model=SupportDetail)
    async def reply_support_ticket(ticket_id: UUID, body: SupportReply, request: Request):
        identity = require(request)
        with repo.db(write=True) as conn:
            admin = actor(conn, identity)
            row = lookup(conn, identity, ticket_id, admin)
            writer(row, identity, admin, body.side, body.revision)
            if row["status"] == "closed":
                raise HTTPException(409, "工单已关闭，请重新打开后回复。")
            record(conn, identity, row, body.side, "reply", body.body)
            return summary(lookup(conn, identity, ticket_id, admin), detail=True)

    @app.post("/api/v2/support/tickets/{ticket_id}/transition", response_model=SupportDetail)
    async def transition_support_ticket(ticket_id: UUID, body: SupportTransition, request: Request):
        identity = require(request)
        with repo.db(write=True) as conn:
            admin = actor(conn, identity)
            row = lookup(conn, identity, ticket_id, admin)
            writer(row, identity, admin, body.side, body.revision)
            current, action = row["status"], body.action
            handler = row["handler_id"]
            if (
                action == "claim"
                and body.side == "support"
                and current in ("open", "in_progress")
                and handler != identity.user_id
            ):
                status, handler = "in_progress", identity.user_id
            elif (
                action == "resolve"
                and body.side == "support"
                and current == "in_progress"
                and handler == identity.user_id
            ):
                status = "resolved"
            elif (
                action == "close"
                and current != "closed"
                and (body.side == "requester" or current == "resolved")
            ):
                status = "closed"
            elif action == "reopen" and current in ("resolved", "closed"):
                status, handler = "open", None
            else:
                raise HTTPException(409, "当前工单状态不允许此操作。")
            record(conn, identity, row, body.side, action, status=status, handler=handler)
            return summary(lookup(conn, identity, ticket_id, admin), detail=True)
