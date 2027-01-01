"""Immutable batch membership and irrevocable pre-dispatch decisions."""

from __future__ import annotations

from dataclasses import dataclass
import hmac
from time import time

from pydantic import ValidationError

from ..domain import StaleScope
from .operation_journal import OperationRefused, OperationScope


@dataclass(frozen=True)
class BatchReservation:
    target: str
    batch: str
    executor: str
    scope: OperationScope

    def admit(self, db, owner, target, thread, operation, fingerprint, scope):
        """This transition and the single-operation insert share a transaction."""
        if self.scope != scope or self.target != target:
            raise StaleScope("批次的连接或原生账号已变化。")
        changed = db.execute(
            """UPDATE central_batch_members SET decision='admitted',updated_at=?
               WHERE target_id=? AND batch_id=? AND thread_id=? AND operation_id=?
               AND decision='pending' AND fingerprint=? AND EXISTS (
                   SELECT 1 FROM central_batches WHERE target_id=? AND batch_id=?
                   AND executor_id=? AND actor_device=? AND user_id=? AND workspace_id=?
                   AND account_scope=? AND origin_epoch=?)""",
            (
                time(),
                target,
                self.batch,
                thread,
                operation,
                fingerprint,
                target,
                self.batch,
                self.executor,
                owner.device_id,
                owner.user_id,
                owner.workspace_id,
                scope.account,
                scope.epoch,
            ),
        ).rowcount
        if changed != 1:
            raise OperationRefused("duplicate", "批次项目已变化，请核对原批次。")


class BatchLedger:
    def __init__(self, journal, batch_type):
        self.batch_type = batch_type
        self.journal = journal
        self.repo = journal.repo

    def authorize(self, db, owner, target):
        self.journal.registry.require_active(db, owner)
        self.journal.registry.owned(db, owner, target)

    def reserve(self, db, owner, target, body, scope, executor):
        batch = str(body.batchId)
        fingerprint = self.journal.fingerprint(owner, target, "", "batch", body)
        self.authorize(db, owner, target)
        row = db.execute(
            "SELECT * FROM central_batches WHERE target_id=? AND batch_id=?", (target, batch)
        ).fetchone()
        if row is not None:
            scope.require_owner(row, owner)
            if not hmac.compare_digest(row["fingerprint"], fingerprint):
                raise OperationRefused("duplicate", "批次 ID 对应的内容或顺序已变化。")
            return None
        for ident in (batch, *(str(i.operationId) for i in body.items)):
            self.journal.check_available_id(db, target, ident, owner, scope)
            row = db.execute(
                """SELECT workspace_id,user_id,account_scope FROM central_operations
                   WHERE target_id=? AND operation_id=?""",
                (target, ident),
            ).fetchone()
            if row:
                scope.require_owner(row, owner)
                raise OperationRefused("duplicate", "此标识已用于其他操作，请核对原记录。")
        # The manifest and every member ID are new within this transaction.
        scope.require_identity()
        if body.connectionEpoch != scope.epoch:
            raise OperationRefused("stale", "环境连接已变化，请刷新后重新操作。")
        self.journal.ensure_capacity(db, target, len(body.items))
        now = time()
        db.execute(
            """INSERT INTO central_batches
               (target_id,batch_id,workspace_id,user_id,actor_device,account_scope,origin_epoch,
                executor_id,action,fingerprint,item_count,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                target,
                batch,
                owner.workspace_id,
                owner.user_id,
                owner.device_id,
                scope.account,
                scope.epoch,
                executor,
                body.action,
                fingerprint,
                len(body.items),
                now,
            ),
        )
        db.executemany(
            """INSERT INTO central_batch_members
               (target_id,batch_id,position,thread_id,operation_id,fingerprint,decision,updated_at)
               VALUES(?,?,?,?,?,?,'pending',?)""",
            [
                (
                    target,
                    batch,
                    position,
                    item.threadId,
                    str(item.operationId),
                    self.journal.fingerprint(owner, target, item.threadId, body.action, body.operation(item)),
                    now,
                )
                for position, item in enumerate(body.items)
            ],
        )
        return BatchReservation(target, batch, executor, scope)

    def close(self, db, reservation, rejected=None):
        # Only unadmitted members can be skipped. A crash after admission
        # leaves a real submitting/unknown operation, never a false skip.
        db.execute(
            """UPDATE central_batch_members
               SET decision=CASE WHEN operation_id=? THEN 'rejected' ELSE 'skipped' END, updated_at=?
               WHERE target_id=? AND batch_id=? AND decision='pending'
               AND EXISTS (SELECT 1 FROM central_batches WHERE target_id=? AND batch_id=? AND executor_id=?)""",
            (
                rejected,
                time(),
                reservation.target,
                reservation.batch,
                reservation.target,
                reservation.batch,
                reservation.executor,
            ),
        )

    def verify_manifest(self, owner, target, row, members):
        # Unadmitted members have no operation row. Verify their original intent
        # and the complete ordered request using the same models as reservation.
        try:
            body = self.batch_type(
                batchId=row["batch_id"],
                connectionEpoch=row["origin_epoch"],
                action=row["action"],
                confirmed=True,
                items=[
                    dict(
                        threadId=m["thread_id"],
                        operationId=m["operation_id"],
                        archived=row["action"] == "unarchive",
                    )
                    for m in members
                ],
            )
        except ValidationError:
            raise KeyError("batch") from None

        def matches(actual, expected):
            return isinstance(actual, str) and actual.isascii() and hmac.compare_digest(actual, expected)

        for member, item in zip(members, body.items):
            if str(item.operationId) != member["operation_id"]:
                raise KeyError("batch")
            expected = self.journal.fingerprint(
                owner, target, item.threadId, body.action, body.operation(item)
            )
            # Only delete allows a mix of archived and live items. The stored
            # member fingerprint records each item's original archive flag.
            if body.action == "delete" and not matches(member["fingerprint"], expected):
                item.archived = True
                expected = self.journal.fingerprint(
                    owner, target, item.threadId, body.action, body.operation(item)
                )
            if not matches(member["fingerprint"], expected):
                raise KeyError("batch")
        if not matches(row["fingerprint"], self.journal.fingerprint(owner, target, "", "batch", body)):
            raise KeyError("batch")

    def record(self, owner, target, batch, scope):
        with self.repo.db() as db:
            self.authorize(db, owner, target)
            row = db.execute(
                "SELECT * FROM central_batches WHERE target_id=? AND batch_id=?", (target, batch)
            ).fetchone()
            scope.require_owner(row, owner)
            actor = row["actor_device"]
            if not isinstance(actor, str) or not actor.strip():
                raise KeyError("batch")
            # Every ID is reserved, even for skipped members. Join by that
            # key alone so an inconsistent operation cannot look absent.
            members = db.execute(
                """SELECT m.position,m.thread_id,m.operation_id,m.decision,m.fingerprint,
                          o.operation_id AS recorded_id,o.state,o.reviewed_at,
                          (m.thread_id=o.thread_id AND m.fingerprint=o.fingerprint AND o.action=?
                           AND o.workspace_id=? AND o.user_id=? AND o.account_scope=?
                           AND o.origin_epoch=? AND o.actor_device=?) AS consistent
                   FROM central_batch_members m LEFT JOIN central_operations o
                     ON m.target_id=o.target_id AND m.operation_id=o.operation_id
                   WHERE m.target_id=? AND m.batch_id=? ORDER BY m.position""",
                (
                    row["action"],
                    owner.workspace_id,
                    owner.user_id,
                    scope.account,
                    row["origin_epoch"],
                    actor,
                    target,
                    batch,
                ),
            ).fetchall()
        if len(members) != row["item_count"]:
            raise KeyError("batch")
        self.verify_manifest(owner, target, row, members)
        items = []
        for position, member in enumerate(members):
            admitted = member["decision"] == "admitted"
            if member["position"] != position or admitted != (member["recorded_id"] is not None):
                raise KeyError("batch")
            state = member["state"] if admitted else member["decision"]
            if admitted:
                # Only interaction writes can await a separate confirmation.
                if not member["consistent"] or state not in (
                    "submitting",
                    "confirmed",
                    "rejected",
                    "unknown",
                ):
                    raise KeyError("batch")
                if member["reviewed_at"] is not None and state != "unknown":
                    raise KeyError("batch")
            elif state not in ("pending", "skipped", "rejected"):
                raise KeyError("batch")
            item = {
                "threadId": member["thread_id"],
                "operationId": member["operation_id"],
                "state": state,
                "reviewed": member["reviewed_at"] is not None,
            }
            if admitted and state == "rejected" and row["action"] == "delete":
                item["deleteBlock"] = self.journal.delete_diagnostics.get((target, member["operation_id"]))
            items.append(item)
        return {
            "targetId": target,
            "batchId": batch,
            "action": row["action"],
            "epoch": row["origin_epoch"],
            "items": items,
        }
