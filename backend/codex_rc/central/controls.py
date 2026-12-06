"""Explicitly initiated, owner-scoped thread operations with a durable journal."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import hmac
import json
import logging
from time import time, monotonic
from math import isfinite
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from ..domain import StaleScope, Conflict, ThreadState
from ..attachments import image_inputs
from ..rpc import RpcError
from ..lifecycle import Lifecycle, DeleteBlocked
from ..workspaces import Workspaces
from ..schemas import ThreadSummary
from .schemas import StrictBody
from .catalog import TargetReadUnavailable, ScopedCursor

log = logging.getLogger(__name__)

DELETE_REFUSALS = frozenset(
    {
        "thread_writer_active",
        "thread_worker_owned",
        "thread_attached_dependency",
        "thread_fork_dependency",
        "thread_not_persisted",
    }
)


class OperationBody(StrictBody):
    operationId: UUID
    connectionEpoch: str = Field(min_length=1, max_length=128)


class MessageBody(OperationBody):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]
    expectedTurnId: str | None = Field(max_length=128)
    images: list[Annotated[str, StringConstraints(max_length=1_350_000)]] = Field(
        default_factory=list, max_length=2
    )


class InterruptBody(OperationBody):
    expectedTurnId: str = Field(min_length=1, max_length=128)


class InteractionBody(OperationBody):
    choice: Literal["accept", "acceptForSession", "decline", "cancel"] | None = None
    answers: (
        dict[
            Annotated[str, StringConstraints(min_length=1, max_length=128)],
            Annotated[
                list[Annotated[str, StringConstraints(min_length=1, max_length=8000)]],
                Field(min_length=1, max_length=1),
            ],
        ]
        | None
    ) = Field(default=None, max_length=32)


class CreateBody(OperationBody):
    cwd: str = Field(min_length=1, max_length=4096)


class RenameBody(OperationBody):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    archived: bool = False


class DeleteBody(OperationBody):
    confirmId: str = Field(min_length=1, max_length=128)
    archived: bool = False


class SettingsBody(OperationBody):
    permissions: str | None = Field(default=None, min_length=1, max_length=150)
    model: str | None = Field(default=None, min_length=1, max_length=150)
    effort: str | None = Field(default=None, min_length=1, max_length=80)
    serviceTier: str | None = Field(default=None, max_length=80)


class QueueBody(OperationBody):
    expectedSnapshot: str = Field(pattern="^[0-9a-f]{32}$")


class QueueTextBody(QueueBody):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]


class QueueReorderBody(QueueBody):
    order: list[Annotated[str, StringConstraints(min_length=1, max_length=128)]] = Field(max_length=500)


class QueueStartBody(QueueBody):
    itemId: str = Field(min_length=1, max_length=128)


class DeleteBlockView(BaseModel):
    reason: Literal[
        "active_references", "occupied_elsewhere", "attached_dependency", "fork_dependency", "unverifiable"
    ]
    activeReferenceCount: int | None = Field(ge=0)


class OperationView(BaseModel):
    targetId: str
    threadId: str | None
    operationId: str
    action: Literal[
        "resume",
        "message",
        "interrupt",
        "interaction",
        "create",
        "rename",
        "archive",
        "unarchive",
        "delete",
        "settings",
        "permissions",
        "queue_add",
        "queue_update",
        "queue_delete",
        "queue_reorder",
        "queue_start",
    ]
    state: Literal["submitting", "awaiting_confirmation", "confirmed", "rejected", "unknown"]
    updatedAt: float
    reviewed: bool
    deleteBlock: DeleteBlockView | None = None


class OperationList(BaseModel):
    items: list[OperationView]


class OperationHistory(OperationList):
    nextCursor: str | None = None


class BatchItem(StrictBody):
    threadId: str = Field(min_length=1, max_length=128)
    operationId: UUID
    archived: bool = False


class BatchBody(StrictBody):
    connectionEpoch: str = Field(min_length=1, max_length=128)
    action: Literal["archive", "unarchive", "delete"]
    confirmed: Literal[True]
    items: list[BatchItem] = Field(min_length=1, max_length=20)


class BatchResultItem(BaseModel):
    threadId: str
    operationId: str
    state: Literal["confirmed", "rejected", "unknown", "submitting", "awaiting_confirmation", "skipped"]
    deleteBlock: DeleteBlockView | None = None


class BatchResult(BaseModel):
    targetId: str
    epoch: str
    items: list[BatchResultItem]


class ControlView(BaseModel):
    targetId: str
    epoch: str
    thread: ThreadSummary


class InteractionView(BaseModel):
    targetId: str
    threadId: str
    epoch: str
    attached: bool
    pendingUncertain: bool
    needsAttention: bool
    pending: list[dict[str, Any]]


@dataclass(frozen=True)
class OperationScope:
    account: str | None
    epoch: str | None

    def includes(self, row):
        if row["account_scope"] is not None:
            return row["account_scope"] == self.account
        return self.account is None and self.epoch is not None and row["origin_epoch"] == self.epoch

    @property
    def query(self):
        return "(account_scope=? OR (account_scope IS NULL AND origin_epoch=?))"

    @property
    def parameters(self):
        return self.account, self.epoch if self.account is None else None

    def allow_lookup(self, row):
        # Explicit ID reconciliation can expose only status for legacy and offline unknowns.
        return self.includes(row) or (
            row["state"] == "unknown" and (row["account_scope"] is None or self.epoch is None)
        )


class CentralOperations:
    def __init__(self, registry, key):
        self.registry = registry
        self.repo = registry.repo
        self.key = key
        # A bounded-lived diagnostic snapshot, not an authoritative live
        # reference count or a durable operation state. Never used to authorize.
        self.delete_diagnostics = {}
        # A previous process might have exited after delivery but before recording
        # the result. Never repeat an unfinished operation after restart.
        with self.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET state='unknown',updated_at=? WHERE state IN ('submitting','awaiting_confirmation')",
                (time(),),
            )

    def view(self, row, *, restricted=False):
        result = {
            "targetId": row["target_id"],
            "threadId": None if restricted else row["thread_id"] or None,
            "operationId": row["operation_id"],
            "action": row["action"],
            "state": row["state"],
            "updatedAt": row["updated_at"],
            "reviewed": row["reviewed_at"] is not None,
        }
        if not restricted and row["action"] == "delete" and row["state"] == "rejected":
            result["deleteBlock"] = self.delete_diagnostics.get((row["target_id"], row["operation_id"]))
        return result

    def begin(self, owner, target, thread, action, body, authorize, scope, request_key=None):
        operation = str(body.operationId)
        fingerprint_fields = [
            owner.workspace_id,
            owner.user_id,
            target,
            thread,
            action,
            body.model_dump(mode="json"),
        ]
        if request_key is not None:
            fingerprint_fields.append(request_key)
        fingerprint = hmac.new(
            self.key,
            json.dumps(
                fingerprint_fields,
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
            hashlib.sha256,
        ).hexdigest()
        with self.repo.db(write=True) as db:
            self.registry.require_active(db, owner)
            binding = self.registry.owned(db, owner, target)
            if "kind" in binding.keys():
                if db.execute(
                    "SELECT 1 FROM local_legacy_operations WHERE user_id=? AND operation_id=?",
                    (owner.user_id, operation),
                ).fetchone():
                    raise HTTPException(409, "此操作 ID 来自旧 Local 入口，请在原记录核对。")
                if db.execute(
                    """SELECT 1 FROM local_legacy_operations WHERE user_id=?
                       AND unresolved=1 AND reviewed_at IS NULL LIMIT 1""",
                    (owner.user_id,),
                ).fetchone():
                    raise HTTPException(409, "请先在运行环境中核对旧 Local 入口的未决操作。")
            row = db.execute(
                "SELECT * FROM central_operations WHERE target_id=? AND operation_id=?", (target, operation)
            ).fetchone()
            if row:
                if (
                    row["workspace_id"] != owner.workspace_id
                    or row["user_id"] != owner.user_id
                    or not scope.allow_lookup(row)
                ):
                    raise HTTPException(409, "操作标识的账户或连接已变化，请按原记录核对。")
                if not hmac.compare_digest(row["fingerprint"], fingerprint):
                    raise HTTPException(409, "操作 ID 对应的内容已变化。")
                return self.view(row, restricted=not scope.includes(row))
            authorize()
            if db.execute(
                """SELECT 1 FROM central_operations WHERE target_id=? AND thread_id=? AND
                    (state IN ('submitting','awaiting_confirmation') OR (state='unknown' AND reviewed_at IS NULL)) LIMIT 1""",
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
                """INSERT INTO central_operations
                    (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                     created_at,updated_at,account_scope,actor_device,origin_epoch)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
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
                    scope.account,
                    owner.device_id,
                    scope.epoch,
                ),
            )
            return None

    def finish(self, target, operation, state, created_thread=None, *, delete_block=None):
        with self.repo.db(write=True) as db:
            if created_thread and state == "confirmed":
                db.execute(
                    """UPDATE central_operations SET state=?,updated_at=?,thread_id=?
                    WHERE target_id=? AND operation_id=? AND action='create' AND thread_id='' AND state='submitting'""",
                    (state, time(), created_thread, target, operation),
                )
            else:
                changed = db.execute(
                    "UPDATE central_operations SET state=?,updated_at=? WHERE target_id=? AND operation_id=? AND state='submitting'",
                    (state, time(), target, operation),
                ).rowcount
                if changed and state == "rejected" and delete_block:
                    self.delete_diagnostics[(target, operation)] = delete_block
                    while len(self.delete_diagnostics) > 1000:
                        self.delete_diagnostics.pop(next(iter(self.delete_diagnostics)))

    def confirmed_interaction(self, target, operation):
        with self.repo.db(write=True) as db:
            db.execute(
                """UPDATE central_operations SET state='confirmed',updated_at=?
                WHERE target_id=? AND operation_id=? AND action='interaction'
                AND state IN ('submitting','awaiting_confirmation','unknown')""",
                (time(), target, operation),
            )

    def connection_lost(self, target):
        with self.repo.db(write=True) as db:
            db.execute(
                """UPDATE central_operations SET state='unknown',updated_at=?
                WHERE target_id=? AND action='interaction' AND state IN ('submitting','awaiting_confirmation')""",
                (time(), target),
            )

    def lookup(self, db, owner, target, operation, scope):
        self.registry.require_active(db, owner)
        self.registry.owned(db, owner, target)
        row = db.execute(
            "SELECT * FROM central_operations WHERE target_id=? AND operation_id=? AND workspace_id=? AND user_id=?",
            (target, operation, owner.workspace_id, owner.user_id),
        ).fetchone()
        if row is None or not scope.allow_lookup(row):
            raise KeyError(operation)
        return row

    def record(self, owner, target, operation, scope):
        with self.repo.db() as db:
            row = self.lookup(db, owner, target, operation, scope)
            return self.view(row, restricted=not scope.includes(row))

    def review(self, owner, target, operation, scope):
        with self.repo.db(write=True) as db:
            row = self.lookup(db, owner, target, operation, scope)
            if row["state"] != "unknown":
                raise HTTPException(409, "操作记录已变化，请刷新核对。")
            if row["reviewed_at"] is None:
                db.execute(
                    "UPDATE central_operations SET reviewed_at=? WHERE target_id=? AND operation_id=?",
                    (time(), target, operation),
                )
                self.repo.audit_event(db, owner, "operation.review", "success", target, operation=operation)
        return self.record(owner, target, operation, scope)

    def recent(self, owner, target, thread, scope):
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            where = "action='create'" if thread is None else "thread_id=?"
            params = (target, owner.workspace_id, owner.user_id, *scope.parameters) + (
                () if thread is None else (thread,)
            )
            return [
                self.view(row)
                for row in db.execute(
                    "SELECT * FROM central_operations WHERE target_id=? AND workspace_id=? AND user_id=? AND "
                    + scope.query
                    + " AND "
                    + where
                    + " ORDER BY updated_at DESC LIMIT 30",
                    params,
                )
            ]

    def history(self, owner, target, scope, *, thread=None, state=None, cursor=None, limit=30):
        scoped = ScopedCursor(
            self.key,
            (
                "operation-history",
                owner.workspace_id,
                owner.user_id,
                target,
                scope.account,
                scope.epoch,
                thread,
                state,
            ),
        )
        anchor = scoped.unpack(cursor)
        params = [target, owner.workspace_id, owner.user_id, *scope.parameters]
        where = "target_id=? AND workspace_id=? AND user_id=? AND " + scope.query
        if thread is not None:
            where += " AND thread_id=?"
            params.append(thread)
        if state is not None:
            where += " AND state=?"
            params.append(state)
        if anchor is not None:
            try:
                updated, ident = json.loads(anchor)
                if type(updated) not in (int, float) or not isfinite(updated) or str(UUID(ident)) != ident:
                    raise ValueError()
            except (ValueError, TypeError):
                raise Conflict("操作记录分页已失效。") from None
            where += " AND (updated_at<? OR (updated_at=? AND operation_id<?))"
            params.extend((updated, updated, ident))
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            rows = db.execute(
                "SELECT * FROM central_operations WHERE "
                + where
                + " ORDER BY updated_at DESC,operation_id DESC LIMIT ?",
                (*params, limit + 1),
            ).fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            scoped.pack(json.dumps([rows[-1]["updated_at"], rows[-1]["operation_id"]])) if more else None
        )
        return {"items": [self.view(row) for row in rows], "nextCursor": next_cursor}


def install_control_routes(app, connections, require, key):
    journal = CentralOperations(connections.registry, key)
    connections.on_interaction_resolved = journal.confirmed_interaction
    connections.on_connection_lost = journal.connection_lost
    budget = app.state.read_budget

    async def operation_scope(owner, target):
        try:
            entry = connections.reader(owner, target)
        except Conflict:
            return OperationScope(None, None)
        epoch = entry.manager.epoch
        try:
            async with asyncio.timeout(5):
                account = await entry.usage.account_identity()
        except (RpcError, ConnectionError, TimeoutError):
            account = None
        if connections.reader(owner, target) is not entry or epoch != entry.manager.epoch:
            raise StaleScope("环境或账户已变化。")
        stable = None
        if account:
            data = json.dumps(
                ["central-operations-v1", owner.workspace_id, owner.user_id, target, *account],
                separators=(",", ":"),
            ).encode()
            stable = hmac.new(key, data, hashlib.sha256).hexdigest()
        return OperationScope(stable, epoch)

    async def execute(owner, target, thread, action, body, request_key=None):
        if (action == "create" and thread != "") or (action != "create" and not 1 <= len(thread) <= 128):
            raise HTTPException(422, "会话 ID 无效。")
        entry = None

        def authorize():
            nonlocal entry
            current = connections.reader(owner, target)
            if (
                current.manager.epoch != scope.epoch
                or scope.epoch != body.connectionEpoch
                or (entry is not None and current is not entry)
            ):
                raise StaleScope("运行环境连接已变化。")
            entry = current

        try:
            scope = await operation_scope(owner, target)
            previous = journal.begin(owner, target, thread, action, body, authorize, scope, request_key)
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        if previous:
            return previous
        operation = str(body.operationId)
        sent = False

        def before_send():
            nonlocal sent
            authorize()
            if action == "interaction" and connections.interaction_claims:
                state = entry.manager.require(thread)
                req = state.pending.get(request_key) or state.async_pending.get(request_key)
                if req is None:
                    raise Conflict("交互请求已变化。")
                connections.interaction_claims.claim(target, thread, req, operation)
            sent = True

        state = "rejected"
        created_thread = None
        delete_block = None
        try:
            authorize()
            manager = entry.manager
            async with asyncio.timeout(35):
                if action == "resume":
                    await manager.resume_saved(thread, before_send=before_send)
                elif action == "create":
                    created_thread = await Workspaces(manager).start_remote(
                        body.cwd, before_send=before_send, authorize=authorize, windows=entry.windows
                    )
                elif action in {"rename", "archive", "unarchive", "delete"}:
                    await Lifecycle(manager).change(
                        thread,
                        action,
                        archived=action == "unarchive" or getattr(body, "archived", False),
                        name=getattr(body, "name", None),
                        before_send=before_send,
                    )
                else:
                    # Verify this current-account thread before a write. A just-created,
                    # unmaterialized thread can be verified via native read instead.
                    await Lifecycle(manager).find(thread, False)
                    authorize()
                    if action == "message":
                        images = []
                        model = None
                        if body.images:
                            catalog = await entry.usage.models(thread)
                            state_now = manager.require(thread)
                            model = state_now.summary().get("model")
                            available = next(
                                (item for item in catalog["items"] if item["model"] == model), None
                            )
                            if not available or "image" not in (available.get("inputModalities") or []):
                                raise Conflict("当前模型图片输入能力不可用。")
                            images = await asyncio.to_thread(image_inputs, body.images)
                            authorize()

                        def message_claim():
                            current = manager.require(thread)
                            if (
                                not current.attached
                                or current.pending
                                or current.pending_uncertain
                                or (current.metadata.get("status") or {}).get("activeFlags")
                                or current.active_turn != body.expectedTurnId
                            ):
                                raise Conflict("会话或待交互状态已变化。")
                            if images and current.summary().get("model") != model:
                                raise Conflict("模型已变化，请重新核对图片输入能力。")
                            before_send()

                        await manager.send_message(
                            thread,
                            body.text,
                            body.expectedTurnId,
                            operation,
                            images=images,
                            before_send=message_claim,
                        )
                    elif action == "settings":
                        fields = body.model_dump(
                            exclude_unset=True, exclude={"operationId", "connectionEpoch"}
                        )
                        await entry.usage.change(thread, fields, before_send=before_send)
                    elif action == "permissions":
                        await entry.usage.change_profile(thread, body.permissions, before_send=before_send)
                    elif action.startswith("queue_"):
                        await entry.queue.change(
                            thread,
                            action.removeprefix("queue_"),
                            operation,
                            text=getattr(body, "text", None),
                            item_id=request_key or getattr(body, "itemId", None),
                            order=getattr(body, "order", None),
                            expected_snapshot=body.expectedSnapshot,
                            before_send=before_send,
                        )
                    elif action == "interrupt":
                        latest = (
                            await entry.rpc.call("thread/read", {"threadId": thread, "includeTurns": False})
                        )["thread"]
                        authorize()
                        if latest.get("id") != thread or latest.get("status", {}).get("type") != "active":
                            raise Conflict("任务已变化。")
                        await manager.interrupt(thread, body.expectedTurnId, before_send=before_send)
                    elif action == "interaction":
                        await manager.answer(
                            thread, request_key, body.choice, body.answers, operation, before_send=before_send
                        )
                authorize()
                state = "awaiting_confirmation" if action == "interaction" else "confirmed"
        except asyncio.CancelledError:
            state = "unknown" if sent else "rejected"
            raise
        except DeleteBlocked as exc:
            state = "unknown" if sent else "rejected"
            if action == "delete" and not sent:
                delete_block = exc.view()
        except RpcError as exc:
            # Only known native pre-delete refusals prove no history was
            # deleted. Generic server errors, including unrecognized -32600,
            # may represent partially completed deletion and remain unknown.
            if (
                sent
                and action == "delete"
                and (exc.reason in DELETE_REFUSALS or exc.code in {-32601, -32602})
            ):
                state = "rejected"
                reason = {
                    "thread_writer_active": "occupied_elsewhere",
                    "thread_worker_owned": "occupied_elsewhere",
                    "thread_attached_dependency": "attached_dependency",
                    "thread_fork_dependency": "fork_dependency",
                }.get(exc.reason)
                if reason:
                    # Native writer lock / dependency checks prove refusal but
                    # cannot supply a complete count across other processes.
                    delete_block = DeleteBlocked(reason).view()
                log.info(
                    "Native delete refused (%s)",
                    exc.reason if exc.reason in DELETE_REFUSALS else "unsupported_or_invalid_method",
                )
            else:
                state = "unknown" if sent else "rejected"
                if action == "delete" and not sent:
                    delete_block = DeleteBlocked("unverifiable").view()
        except (Conflict, KeyError, PermissionError, ConnectionError, TimeoutError):
            state = "unknown" if sent else "rejected"
            if action == "delete" and not sent:
                delete_block = DeleteBlocked("unverifiable").view()
        except Exception:
            # A malformed or lost response after transmission has unknown outcome.
            state = "unknown" if sent else "rejected"
        finally:
            journal.finish(target, operation, state, created_thread, delete_block=delete_block)
        return journal.record(owner, target, operation, await operation_scope(owner, target))

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/control", response_model=ControlView)
    async def control(target_id: str, thread_id: str, request: Request):
        owner = require(request)
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        budget.acquire(owner.user_id, target_id)
        try:
            entry = connections.reader(owner, target_id)
            epoch = entry.manager.epoch
            async with asyncio.timeout(25):
                scope = await entry.manager.read_scope(thread_id)
            entry.manager.validate_read(scope)
            if connections.reader(owner, target_id) is not entry or epoch != entry.manager.epoch:
                raise StaleScope("运行环境连接已变化。")
            return {"targetId": target_id, "epoch": epoch, "thread": scope.state.summary()}
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError):
            raise TargetReadUnavailable() from None
        finally:
            budget.release(owner.user_id, target_id)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/resume", response_model=OperationView)
    async def resume(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "resume", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/messages", response_model=OperationView)
    async def message(target_id: str, thread_id: str, body: MessageBody, request: Request):
        return await execute(require(request), target_id, thread_id, "message", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/interrupt", response_model=OperationView)
    async def interrupt(target_id: str, thread_id: str, body: InterruptBody, request: Request):
        return await execute(require(request), target_id, thread_id, "interrupt", body)

    @app.post("/api/v2/targets/{target_id}/threads", response_model=OperationView)
    async def create_thread(target_id: str, body: CreateBody, request: Request):
        return await execute(require(request), target_id, "", "create", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/rename", response_model=OperationView)
    async def rename(target_id: str, thread_id: str, body: RenameBody, request: Request):
        return await execute(require(request), target_id, thread_id, "rename", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/archive", response_model=OperationView)
    async def archive(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "archive", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/unarchive", response_model=OperationView)
    async def unarchive(target_id: str, thread_id: str, body: OperationBody, request: Request):
        return await execute(require(request), target_id, thread_id, "unarchive", body)

    @app.delete("/api/v2/targets/{target_id}/threads/{thread_id}", response_model=OperationView)
    async def delete_thread(target_id: str, thread_id: str, body: DeleteBody, request: Request):
        owner = require(request)
        if body.confirmId != thread_id:
            raise HTTPException(422, "删除确认与会话 ID 不一致。")
        return await execute(owner, target_id, thread_id, "delete", body)

    @app.patch("/api/v2/targets/{target_id}/threads/{thread_id}/settings", response_model=OperationView)
    async def settings(target_id: str, thread_id: str, body: SettingsBody, request: Request):
        owner = require(request)
        fields = body.model_dump(exclude_unset=True, exclude={"operationId", "connectionEpoch"})
        if "permissions" in fields:
            if len(fields) != 1 or not body.permissions:
                raise HTTPException(422, "请单独选择有效权限模式。")
            action = "permissions"
        else:
            if not fields or fields.get("model", "x") is None or fields.get("effort", "x") is None:
                raise HTTPException(422, "请选择有效的模型设置。")
            action = "settings"
        return await execute(owner, target_id, thread_id, action, body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/queue", response_model=OperationView)
    async def queue_add(target_id: str, thread_id: str, body: QueueTextBody, request: Request):
        return await execute(require(request), target_id, thread_id, "queue_add", body)

    @app.patch(
        "/api/v2/targets/{target_id}/threads/{thread_id}/queue/{item_id}", response_model=OperationView
    )
    async def queue_update(
        target_id: str, thread_id: str, item_id: str, body: QueueTextBody, request: Request
    ):
        if not 1 <= len(item_id) <= 128:
            raise HTTPException(422, "队列项 ID 无效。")
        return await execute(require(request), target_id, thread_id, "queue_update", body, item_id)

    @app.delete(
        "/api/v2/targets/{target_id}/threads/{thread_id}/queue/{item_id}", response_model=OperationView
    )
    async def queue_delete(target_id: str, thread_id: str, item_id: str, body: QueueBody, request: Request):
        if not 1 <= len(item_id) <= 128:
            raise HTTPException(422, "队列项 ID 无效。")
        return await execute(require(request), target_id, thread_id, "queue_delete", body, item_id)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/queue/reorder", response_model=OperationView)
    async def queue_reorder(target_id: str, thread_id: str, body: QueueReorderBody, request: Request):
        return await execute(require(request), target_id, thread_id, "queue_reorder", body)

    @app.post("/api/v2/targets/{target_id}/threads/{thread_id}/queue/start", response_model=OperationView)
    async def queue_start(target_id: str, thread_id: str, body: QueueStartBody, request: Request):
        return await execute(require(request), target_id, thread_id, "queue_start", body)

    @app.get("/api/v2/targets/{target_id}/threads/{thread_id}/interactions", response_model=InteractionView)
    async def interactions(target_id: str, thread_id: str, request: Request):
        owner = require(request)
        with connections.registry.repo.db() as db:
            connections.registry.require_active(db, owner)
            connections.registry.owned(db, owner, target_id)
        if not 1 <= len(thread_id) <= 128:
            raise HTTPException(422, "会话 ID 无效。")
        budget.acquire(owner.user_id, target_id)
        try:
            entry = connections.reader(owner, target_id)
            manager = entry.manager
            epoch = manager.epoch
            async with asyncio.timeout(25):
                await Lifecycle(manager).find(thread_id, False)
                if connections.reader(owner, target_id) is not entry or manager.epoch != epoch:
                    raise StaleScope("运行环境连接已变化。")
                state = manager.states.get(thread_id)
                attached = bool(
                    state and state.attached and state.metadata.get("status", {}).get("type") != "notLoaded"
                )
                if not attached:
                    # A read never resumes or subscribes to a thread. The
                    # browser can explicitly request the existing resume action.
                    meta = (
                        await entry.rpc.call("thread/read", {"threadId": thread_id, "includeTurns": False})
                    ).get("thread", {})
                    if meta.get("id") != thread_id or not manager.eligible(meta):
                        raise KeyError(thread_id)
                    state = ThreadState(thread_id, meta)
                if connections.reader(owner, target_id) is not entry or manager.epoch != epoch:
                    raise StaleScope("运行环境连接已变化。")
                if attached and state.pending:
                    await manager.recover_approval_contexts(state)
                    if connections.reader(owner, target_id) is not entry or manager.epoch != epoch:
                        raise StaleScope("运行环境连接已变化。")
                summary = state.summary()
                return {
                    "targetId": target_id,
                    "threadId": thread_id,
                    "epoch": epoch,
                    "attached": attached,
                    "pendingUncertain": summary["pendingUncertain"],
                    "needsAttention": summary["needsAttention"],
                    "pending": state.public_pending() if attached else [],
                }
        except StaleScope:
            raise
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except (ConnectionError, TimeoutError, RpcError):
            raise TargetReadUnavailable() from None
        finally:
            budget.release(owner.user_id, target_id)

    @app.post(
        "/api/v2/targets/{target_id}/threads/{thread_id}/interactions/{request_key}/responses",
        response_model=OperationView,
    )
    async def answer(
        target_id: str, thread_id: str, request_key: UUID, body: InteractionBody, request: Request
    ):
        owner = require(request)
        if (body.choice is None) == (body.answers is None):
            raise HTTPException(422, "请选择审批操作或提供问题答案。")
        return await execute(owner, target_id, thread_id, "interaction", body, str(request_key))

    @app.post("/api/v2/targets/{target_id}/batch", response_model=BatchResult)
    async def batch(target_id: str, body: BatchBody, request: Request):
        owner = require(request)
        entry = connections.reader(owner, target_id)
        if entry.manager.epoch != body.connectionEpoch:
            raise StaleScope("环境连接已变化。")
        if len({item.threadId for item in body.items}) != len(body.items) or len(
            {item.operationId for item in body.items}
        ) != len(body.items):
            raise HTTPException(422, "批量项目或操作 ID 重复。")
        if (body.action == "archive" and any(i.archived for i in body.items)) or (
            body.action == "unarchive" and not all(i.archived for i in body.items)
        ):
            raise HTTPException(422, "归档状态与批量操作不一致。")
        results = []
        stop = False
        deadline = monotonic() + 45
        for item in body.items:
            delete_block = None
            if stop or monotonic() > deadline:
                state = "skipped"
            else:
                try:
                    if (
                        connections.reader(owner, target_id) is not entry
                        or entry.manager.epoch != body.connectionEpoch
                    ):
                        raise StaleScope("环境连接已变化。")
                    fields = {"operationId": item.operationId, "connectionEpoch": body.connectionEpoch}
                    op_body = (
                        DeleteBody(**fields, confirmId=item.threadId, archived=item.archived)
                        if body.action == "delete"
                        else OperationBody(**fields)
                    )
                    result = await execute(owner, target_id, item.threadId, body.action, op_body)
                    state = result["state"]
                    delete_block = result.get("deleteBlock")
                    if state in {"unknown", "submitting", "awaiting_confirmation"}:
                        stop = True
                except Conflict:
                    state, stop = "skipped", True
                except HTTPException as exc:
                    if exc.status_code not in (409, 422, 429):
                        raise
                    # A 409 may represent an unreviewed prior operation.
                    # Stop instead of proceeding after an uncertain conflict.
                    state, stop = "rejected", True
            results.append(
                {
                    "threadId": item.threadId,
                    "operationId": str(item.operationId),
                    "state": state,
                    "deleteBlock": delete_block,
                }
            )
        if connections.reader(owner, target_id) is not entry or entry.manager.epoch != body.connectionEpoch:
            raise StaleScope("环境或账户已变化，请按原操作 ID 核对结果。")
        return {"targetId": target_id, "epoch": body.connectionEpoch, "items": results}

    @app.get("/api/v2/targets/{target_id}/operation-history", response_model=OperationHistory)
    async def operation_history(
        target_id: str,
        request: Request,
        threadId: str | None = Query(None, min_length=1, max_length=128),
        state: Literal["submitting", "awaiting_confirmation", "confirmed", "rejected", "unknown"]
        | None = None,
        cursor: str | None = Query(None, max_length=4200),
        limit: int = Query(30, ge=1, le=100),
    ):
        owner = require(request)
        return journal.history(
            owner,
            target_id,
            await operation_scope(owner, target_id),
            thread=threadId,
            state=state,
            cursor=cursor,
            limit=limit,
        )

    @app.get("/api/v2/targets/{target_id}/operations/{operation_id}", response_model=OperationView)
    async def operation(target_id: str, operation_id: UUID, request: Request):
        owner = require(request)
        return journal.record(owner, target_id, str(operation_id), await operation_scope(owner, target_id))

    @app.post("/api/v2/targets/{target_id}/operations/{operation_id}/review", response_model=OperationView)
    async def review(target_id: str, operation_id: UUID, request: Request):
        owner = require(request)
        return journal.review(owner, target_id, str(operation_id), await operation_scope(owner, target_id))

    @app.get("/api/v2/targets/{target_id}/operations", response_model=OperationList)
    async def operations(
        target_id: str,
        request: Request,
        threadId: str | None = Query(default=None, min_length=1, max_length=128),
    ):
        owner = require(request)
        return {"items": journal.recent(owner, target_id, threadId, await operation_scope(owner, target_id))}
