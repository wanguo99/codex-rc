"""Explicitly initiated, owner-scoped thread operations with a durable journal."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from time import time
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from ..domain import Conflict
from ..rpc import RpcError
from ..schemas import ThreadSummary
from .schemas import StrictBody
from .catalog import TargetReadUnavailable


class OperationBody(StrictBody):
    operationId: UUID
    connectionEpoch: str = Field(min_length=1, max_length=128)


class MessageBody(OperationBody):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]
    expectedTurnId: str | None = Field(max_length=128)


class InterruptBody(OperationBody):
    expectedTurnId: str = Field(min_length=1, max_length=128)


class OperationView(BaseModel):
    targetId: str
    threadId: str
    operationId: str
    action: Literal["resume", "message", "interrupt"]
    state: Literal["submitting", "confirmed", "rejected", "unknown"]
    updatedAt: float
    reviewed: bool


class OperationList(BaseModel):
    items: list[OperationView]


class ControlView(BaseModel):
    targetId: str
    epoch: str
    thread: ThreadSummary


class CentralOperations:
    def __init__(self, registry, key):
        self.registry = registry
        self.repo = registry.repo
        self.key = key
        # A previous process might have exited after delivery but before recording
        # the result. Never repeat an unfinished operation after restart.
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET state='unknown',updated_at=? WHERE state='submitting'",
                (time(),),
            )

    @staticmethod
    def view(row):
        return {
            "targetId": row["target_id"],
            "threadId": row["thread_id"],
            "operationId": row["operation_id"],
            "action": row["action"],
            "state": row["state"],
            "updatedAt": row["updated_at"],
            "reviewed": row["reviewed_at"] is not None,
        }

    def begin(self, owner, target, thread, action, body, authorize):
        operation = str(body.operationId)
        fingerprint = hmac.new(
            self.key,
            json.dumps(
                [owner.workspace_id, owner.user_id, target, thread, action, body.model_dump(mode="json")],
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
            hashlib.sha256,
        ).hexdigest()
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            row = db.execute(
                "SELECT * FROM central_operations WHERE target_id=? AND operation_id=?", (target, operation)
            ).fetchone()
            if row:
                if not hmac.compare_digest(row["fingerprint"], fingerprint):
                    raise HTTPException(409, "操作 ID 对应的内容已变化。")
                return self.view(row)
            authorize()
            if db.execute(
                """SELECT 1 FROM central_operations WHERE target_id=? AND thread_id=? AND
                    (state='submitting' OR (state='unknown' AND reviewed_at IS NULL)) LIMIT 1""",
                (target, thread),
            ).fetchone():
                raise HTTPException(409, "此会话有待核对的操作，请先查看操作记录。")
            if (
                db.execute(
                    "SELECT COUNT(*) FROM central_operations WHERE target_id=? AND state='submitting'",
                    (target,),
                ).fetchone()[0]
                >= 4
            ):
                raise HTTPException(429, "此环境正在处理其他操作，请稍候。")
            db.execute(
                "DELETE FROM central_operations WHERE target_id=? AND updated_at<? AND state IN ('confirmed','rejected')",
                (target, time() - 30 * 86400),
            )
            if (
                db.execute("SELECT COUNT(*) FROM central_operations WHERE target_id=?", (target,)).fetchone()[
                    0
                ]
                >= 10000
            ):
                raise HTTPException(503, "操作记录容量已满。")
            now = time()
            db.execute(
                "INSERT INTO central_operations VALUES (?,?,?,?,?,?,?,?,?,?,NULL)",
                (
                    target,
                    owner.workspace_id,
                    owner.user_id,
                    operation,
                    thread,
                    action,
                    fingerprint,
                    "submitting",
                    now,
                    now,
                ),
            )
            return None

    def finish(self, target, operation, state):
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET state=?,updated_at=? WHERE target_id=? AND operation_id=? AND state='submitting'",
                (state, time(), target, operation),
            )

    def record(self, owner, target, operation):
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            row = db.execute(
                "SELECT * FROM central_operations WHERE target_id=? AND operation_id=? AND workspace_id=? AND user_id=?",
                (target, operation, owner.workspace_id, owner.user_id),
            ).fetchone()
            if not row:
                raise KeyError(operation)
            return self.view(row)

    def review(self, owner, target, operation):
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            if not db.execute(
                """UPDATE central_operations SET reviewed_at=COALESCE(reviewed_at,?)
                    WHERE target_id=? AND operation_id=? AND user_id=? AND workspace_id=? AND state='unknown'""",
                (time(), target, operation, owner.user_id, owner.workspace_id),
            ).rowcount:
                raise HTTPException(409, "操作记录已变化，请刷新核对。")
        self.repo.audit(owner, "operation.review", "success", target)
        return self.record(owner, target, operation)

    def recent(self, owner, target, thread):
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            return [
                self.view(row)
                for row in db.execute(
                    """SELECT * FROM central_operations
                WHERE target_id=? AND workspace_id=? AND user_id=? AND thread_id=? ORDER BY updated_at DESC LIMIT 30""",
                    (target, owner.workspace_id, owner.user_id, thread),
                )
            ]


def install_control_routes(app, connections, require, key):
    journal = CentralOperations(connections.registry, key)
    control_reads: dict[str, int] = {}

    async def execute(owner, target, thread, action, body):
        if not 1 <= len(thread) <= 128:
            raise HTTPException(422, "会话 ID 无效。")
        entry = None

        def authorize():
            nonlocal entry
            current = connections.reader(owner, target)
            if current.manager.epoch != body.connectionEpoch or (entry is not None and current is not entry):
                raise Conflict("运行环境连接已变化。")
            entry = current

        try:
            previous = journal.begin(owner, target, thread, action, body, authorize)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        if previous:
            return previous
        operation = str(body.operationId)
        sent = False

        def before_send():
            nonlocal sent
            authorize()
            sent = True

        state = "rejected"
        try:
            authorize()
            manager = entry.manager
            async with asyncio.timeout(35):
                if action == "resume":
                    await manager.resume_saved(thread, before_send=before_send)
                else:
                    # Verify membership immediately before any write, independently
                    # of cached live state and the user's other environments.
                    result = await entry.rpc.call("thread/list", manager.saved_params(ident=thread))
                    authorize()
                    if not any(
                        t.get("id") == thread and manager.eligible(t) and not t.get("ephemeral")
                        for t in result.get("data", [])
                    ):
                        raise KeyError(thread)
                    if action == "message":
                        await manager.send_message(
                            thread, body.text, body.expectedTurnId, operation, before_send=before_send
                        )
                    elif action == "interrupt":
                        latest = (
                            await entry.rpc.call("thread/read", {"threadId": thread, "includeTurns": False})
                        )["thread"]
                        authorize()
                        if latest.get("id") != thread or latest.get("status", {}).get("type") != "active":
                            raise Conflict("任务已变化。")
                        await manager.interrupt(thread, body.expectedTurnId, before_send=before_send)
                authorize()
                state = "confirmed"
        except asyncio.CancelledError:
            state = "unknown" if sent else "rejected"
            raise
        except (Conflict, KeyError, PermissionError, ConnectionError, TimeoutError, RpcError):
            state = "unknown" if sent else "rejected"
        except Exception:
            # A malformed or lost response after transmission has unknown outcome.
            state = "unknown" if sent else "rejected"
        finally:
            journal.finish(target, operation, state)
            journal.repo.audit(owner, "thread." + action, state, target)
        return journal.record(owner, target, operation)

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/control", response_model=ControlView)
    async def control(target_id: str, thread_id: str, request: Request):
        owner = require(request)
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        if control_reads.get(target_id, 0) >= 4 or sum(control_reads.values()) >= 32:
            raise HTTPException(429, "环境读取请求过多，请稍候。")
        control_reads[target_id] = control_reads.get(target_id, 0) + 1
        try:
            entry = connections.reader(owner, target_id)
            epoch = entry.manager.epoch
            async with asyncio.timeout(25):
                scope = await entry.manager.read_scope(thread_id)
            entry.manager.validate_read(scope)
            if connections.reader(owner, target_id) is not entry or epoch != entry.manager.epoch:
                raise Conflict("运行环境连接已变化。")
            return {"targetId": target_id, "epoch": epoch, "thread": scope.state.summary()}
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError):
            raise TargetReadUnavailable() from None
        finally:
            control_reads[target_id] -= 1
            if not control_reads[target_id]:
                del control_reads[target_id]

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/resume", response_model=OperationView)
    async def resume(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "resume", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/messages", response_model=OperationView)
    async def message(target_id: str, thread_id: str, body: MessageBody, request: Request):
        return await execute(require(request), target_id, thread_id, "message", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/interrupt", response_model=OperationView)
    async def interrupt(target_id: str, thread_id: str, body: InterruptBody, request: Request):
        return await execute(require(request), target_id, thread_id, "interrupt", body)

    @app.get("/api/v2/targets/{target_id}/operations/{operation_id}", response_model=OperationView)
    async def operation(target_id: str, operation_id: UUID, request: Request):
        return journal.record(require(request), target_id, str(operation_id))

    @app.post("/api/v2/targets/{target_id}/operations/{operation_id}/review", response_model=OperationView)
    async def review(target_id: str, operation_id: UUID, request: Request):
        return journal.review(require(request), target_id, str(operation_id))

    @app.get("/api/v2/targets/{target_id}/operations", response_model=OperationList)
    async def operations(
        target_id: str, request: Request, threadId: str = Query(min_length=1, max_length=128)
    ):
        return {"items": journal.recent(require(request), target_id, threadId)}
