"""Durable, owner-scoped records for Codex operations."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
from math import isfinite
from time import time
from typing import Literal
from uuid import UUID, uuid4

from ..domain import Conflict, StaleScope
from .goal_attachments import file_fingerprint
from .operation_capacity import CAPACITY, operation_usage
from .operation_recovery import OperationRecovery
from .scoped_cursor import ScopedCursor

CONNECTION_ACCOUNT_PREFIX = "connection:"


class OperationRefused(Exception):
    def __init__(
        self,
        reason: Literal["conflict", "busy", "capacity", "duplicate", "identity", "interaction", "stale"],
        message: str,
    ):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class OperationScope:
    account: str | None
    epoch: str | None

    def includes(self, row):
        return self.account is not None and row["account_scope"] == self.account

    def require_owner(self, row, owner):
        if (
            not row
            or row["workspace_id"] != owner.workspace_id
            or row["user_id"] != owner.user_id
            or not self.includes(row)
        ):
            raise KeyError("operation")

    @property
    def query(self):
        return "account_scope=?"

    @property
    def parameters(self):
        return (self.account,)

    def allow_lookup(self, row):
        # A settings receipt is only useful in the same scope as its config
        # snapshot. Accountless scopes include the connection epoch.
        if row["action"] in ("plan_tool", "plan_release"):
            return self.includes(row)
        # Only the original Web owner with the exact ID may see status for an
        # unidentifiable historical row. Never show its thread or contents.
        return self.includes(row) or (
            row["state"] == "unknown"
            and (
                self.connection_receipt(row)
                or (
                    self.account is None
                    and (self.epoch is None or (row["account_scope"] is None and row["origin_epoch"] is None))
                )
            )
        )

    @staticmethod
    def connection_receipt(row):
        return (row["account_scope"] or "").startswith(CONNECTION_ACCOUNT_PREFIX)

    def require_identity(self):
        if self.epoch is None or self.account is None:
            raise OperationRefused("identity", "暂时无法核验原生账号，请恢复连接并核对账号。")


class OperationJournal:
    def __init__(self, registry, key):
        self.registry = registry
        self.repo = registry.repo
        if not hasattr(registry, "operation_recovery"):
            registry.operation_recovery = OperationRecovery(self.repo)
        self.recovery = registry.operation_recovery
        self.writer = self.recovery.writer
        self.active = self.recovery.active
        self.key = key
        # A bounded-lived diagnostic snapshot, not an authoritative live
        # reference count or a durable operation state. Never used to authorize.
        self.delete_diagnostics = {}
        self.recovery.restart()

    @contextmanager
    def execution(self):
        executor = str(uuid4())
        self.active.add(executor)
        try:
            yield executor
        finally:
            self.active.remove(executor)

    def ensure_executing(self, target, operation, executor):
        if self.writer.closing.is_set() or executor not in self.active or self.recovery.failed_targets:
            raise Conflict("写入执行已结束。")
        with self.repo.db() as db:
            if not db.execute(
                """SELECT 1 FROM central_operations WHERE target_id=? AND operation_id=?
                   AND executor_id=? AND state='submitting'""",
                (target, operation, executor),
            ).fetchone():
                raise Conflict("操作已失效。")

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

    def fingerprint(self, owner, target, thread, action, body, request_key=None):
        intent = body.intent() if action in {"settings", "permissions"} else body.model_dump(mode="json")
        # Preserve existing single-thread receipts and distinguish confirmed side chat sets.
        if action == "delete" and not intent.get("savedSideChatIds"):
            intent.pop("savedSideChatIds", None)
        fingerprint_fields = [
            owner.workspace_id,
            owner.user_id,
            target,
            thread,
            action,
            intent,
        ]
        if request_key is not None:
            fingerprint_fields.append(request_key)
        digest = hmac.new(
            self.key,
            json.dumps(
                fingerprint_fields,
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
            hashlib.sha256,
        ).hexdigest()
        if action == "goal" and intent.get("useAttachment") is True:
            return file_fingerprint(self.key, digest, intent["objective"])
        return digest

    @staticmethod
    def check_available_id(db, target, operation, owner, scope):
        row = db.execute(
            """SELECT b.workspace_id,b.user_id,b.account_scope FROM central_batch_members m
               JOIN central_batches b USING(target_id,batch_id) WHERE m.target_id=? AND m.operation_id=?
               UNION ALL SELECT workspace_id,user_id,account_scope FROM central_batches
               WHERE target_id=? AND batch_id=? LIMIT 1""",
            (target, operation, target, operation),
        ).fetchone()
        if row:
            scope.require_owner(row, owner)
            raise OperationRefused("duplicate", "此标识已由批次保留，请核对原批次。")

    @staticmethod
    def used(db, target):
        return operation_usage(db, target)

    def ensure_capacity(self, db, target, count=1):
        if self.used(db, target) + count > CAPACITY:
            raise OperationRefused("capacity", "操作记录容量已满，请联系维护人员核对。")

    def unresolved_targets(self, owner):
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            return {
                row[0]
                for row in db.execute(
                    """SELECT DISTINCT target_id FROM central_operations WHERE workspace_id=? AND user_id=?
                   AND state IN ('submitting','awaiting_confirmation','unknown') AND reviewed_at IS NULL""",
                    (owner.workspace_id, owner.user_id),
                )
            }

    def diagnostics(self, db, owner, target, scope):
        self.registry.owned(db, owner, target)
        used = self.used(db, target)
        # Capacity belongs to the target. Pending counts and their age
        # additionally require the matching native account when rows exist.
        rows = db.execute(
            """SELECT account_scope, state, COUNT(*) AS n, MIN(created_at) AS oldest
               FROM central_operations WHERE target_id=? AND workspace_id=? AND user_id=?
               AND state IN ('submitting','awaiting_confirmation','unknown') AND reviewed_at IS NULL
               GROUP BY account_scope,state""",
            (target, owner.workspace_id, owner.user_id),
        ).fetchall()
        visible = not rows or (scope is not None and scope.account is not None)
        matching = [row for row in rows if scope and scope.includes(row)]
        counts = {row["state"]: row["n"] for row in matching}
        oldest = min((row["oldest"] for row in matching), default=None)
        return {
            "used": used,
            "limit": CAPACITY,
            "remaining": max(0, CAPACITY - used),
            "submitting": counts.get("submitting", 0) if visible else None,
            "awaitingConfirmation": counts.get("awaiting_confirmation", 0) if visible else None,
            "unknown": counts.get("unknown", 0) if visible else None,
            "oldestUnresolvedSeconds": max(0.0, time() - oldest) if oldest is not None else None,
        }

    def begin(
        self, db, owner, target, thread, action, body, scope, executor, request_key=None, *, batch=None
    ):
        operation = str(body.operationId)
        fingerprint = self.fingerprint(owner, target, thread, action, body, request_key)
        self.registry.require_active(db, owner)
        self.registry.owned(db, owner, target)
        if batch is None:
            self.check_available_id(db, target, operation, owner, scope)
        row = db.execute(
            "SELECT * FROM central_operations WHERE target_id=? AND operation_id=?", (target, operation)
        ).fetchone()
        if row:
            if (
                not scope.allow_lookup(row)
                or row["workspace_id"] != owner.workspace_id
                or row["user_id"] != owner.user_id
            ):
                raise KeyError(operation)
            if batch is not None:
                raise OperationRefused("duplicate", "操作标识的账户或连接已变化，请按原记录核对。")
            if not hmac.compare_digest(row["fingerprint"], fingerprint):
                raise OperationRefused("duplicate", "操作 ID 对应的内容已变化。")
            return self.view(row, restricted=not scope.includes(row))
        scope.require_identity()
        if scope.epoch != body.connectionEpoch:
            # Only a fresh, unreserved ID can be certified as never sent.
            # A batch member already belongs to a durable reservation.
            if batch is None:
                raise OperationRefused("stale", "环境连接已变化，请刷新后重新操作。")
            raise StaleScope("环境连接已变化。")
        # Config writes serialize across accounts until terminal. Only an
        # unknown result the current owner can review may block a fresh edit.
        if db.execute(
            """SELECT 1 FROM central_operations WHERE target_id=? AND thread_id=? AND
                (thread_id!='' OR action=?) AND
                (state IN ('submitting','awaiting_confirmation') OR
                 (state='unknown' AND reviewed_at IS NULL AND
                  (action NOT IN ('plan_tool','plan_release')
                   OR (workspace_id=? AND user_id=? AND account_scope=?)))) LIMIT 1""",
            (target, thread, action, owner.workspace_id, owner.user_id, scope.account),
        ).fetchone():
            if action == "plan_tool":
                raise OperationRefused("conflict", "此环境有待核对的计划工具设置，请先查看操作记录。")
            raise OperationRefused("conflict", "此会话有待核对的操作，请先查看操作记录。")
        # A settings write and the last check before unsubscribe must never
        # pass one another on different pages. Other threads stay independent.
        if (
            action in ("plan_tool", "plan_release")
            and db.execute(
                """SELECT 1 FROM central_operations WHERE target_id=? AND action=? AND
               (state='submitting' OR (action='plan_tool' AND state='unknown' AND reviewed_at IS NULL
                AND workspace_id=? AND user_id=? AND account_scope=?)) LIMIT 1""",
                (
                    target,
                    "plan_tool" if action == "plan_release" else "plan_release",
                    owner.workspace_id,
                    owner.user_id,
                    scope.account,
                ),
            ).fetchone()
        ):
            raise OperationRefused("conflict", "请先核对计划工具操作记录。")
        if (
            db.execute(
                "SELECT COUNT(*) FROM central_operations WHERE target_id=? AND state='submitting'",
                (target,),
            ).fetchone()[0]
            >= 4
        ):
            raise OperationRefused("busy", "此环境正在处理其他操作，请稍候。")
        if batch is None:
            self.ensure_capacity(db, target)
        else:
            batch.admit(db, owner, target, thread, operation, fingerprint, scope)
        now = time()
        db.execute(
            """INSERT INTO central_operations
                (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                 created_at,updated_at,account_scope,actor_device,origin_epoch,executor_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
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
                executor,
            ),
        )
        return None

    def finish(self, db, target, operation, executor, state, created_thread=None):
        if created_thread and state == "confirmed":
            db.execute(
                """UPDATE central_operations SET state=?,updated_at=?,thread_id=?
                WHERE target_id=? AND operation_id=? AND action='create' AND thread_id='' AND state='submitting' AND executor_id=?""",
                (state, time(), created_thread, target, operation, executor),
            )
        else:
            db.execute(
                "UPDATE central_operations SET state=?,updated_at=? WHERE target_id=? AND operation_id=? AND state='submitting' AND executor_id=?",
                (state, time(), target, operation, executor),
            )

    def remember_block(self, target, operation, delete_block):
        self.delete_diagnostics[(target, operation)] = delete_block
        while len(self.delete_diagnostics) > 1000:
            self.delete_diagnostics.pop(next(iter(self.delete_diagnostics)))

    def confirmed_interaction(self, target, operation):
        self.recovery.resolved(target, operation)

    def connection_lost(self, target):
        self.recovery.disconnected(target)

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

    def pending_plan_tool(self, owner, target, scope, *, thread=None):
        # Offer the existing receipt even if it has fallen off the first page
        # of operation history. A read never reviews or resubmits it.
        with self.repo.db() as db:
            self.registry.require_active(db, owner)
            self.registry.owned(db, owner, target)
            row = db.execute(
                """SELECT operation_id FROM central_operations
                   WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?
                   AND thread_id=? AND action=?
                   AND (state IN ('submitting', 'awaiting_confirmation')
                        OR (state='unknown' AND reviewed_at IS NULL))
                   ORDER BY updated_at DESC, operation_id DESC LIMIT 1""",
                (
                    target,
                    owner.workspace_id,
                    owner.user_id,
                    scope.account,
                    thread or "",
                    "plan_release" if thread is not None else "plan_tool",
                ),
            ).fetchone()
            return row["operation_id"] if row else None

    def review(self, db, owner, target, operation, scope):
        row = self.lookup(db, owner, target, operation, scope)
        if (
            not scope.includes(row)
            and not scope.connection_receipt(row)
            and (row["account_scope"] is not None or row["origin_epoch"] is not None)
        ):
            raise KeyError(operation)
        if row["state"] != "unknown":
            raise OperationRefused("conflict", "操作记录已变化，请刷新核对。")
        if row["reviewed_at"] is None:
            db.execute(
                "UPDATE central_operations SET reviewed_at=? WHERE target_id=? AND operation_id=?",
                (time(), target, operation),
            )
            self.repo.audit_event(db, owner, "operation.review", "success", target, operation=operation)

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
