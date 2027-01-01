"""Recover stranded records without sending, replaying, or inferring success."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import sqlite3
from time import time
from weakref import ref

from .operation_writer import OperationWriter

CONFIRMATION_SECONDS = 60
CHECK_LIMIT = 64


def mark_interrupted(db, now, *, user=None):
    """Only interaction replies have a valid second confirmation phase."""
    db.execute(
        """UPDATE central_operations SET state='unknown',updated_at=?
           WHERE (state='submitting' OR (action='interaction' AND state='awaiting_confirmation'))"""
        + (" AND user_id=?" if user is not None else ""),
        (now, user) if user is not None else (now,),
    )


@dataclass(frozen=True)
class Transition:
    target: str
    operation: str
    executor: str | None
    epoch: str | None
    previous: str
    outcome: str


class OperationRecovery:
    """One execution registry for one service runtime and its journal."""

    def __init__(self, repo):
        self.repo = repo
        self.writer = OperationWriter(repo)
        self.active = set()
        self.claims = {}
        self.evidence = {}
        self.failed_targets = set()
        self.wake = asyncio.Event()

    def restart(self):
        # Only at startup under the service's instance lock. Never invalidate
        # this process's active executors when rebuilding a journal view.
        if self.active:
            return
        with self.repo.db(write=True) as db:
            self.settle(db, tuple(self.evidence.values()))
            mark_interrupted(db, time())
            db.execute(
                "UPDATE central_batch_members SET decision='skipped',updated_at=? WHERE decision='pending'",
                (time(),),
            )
        self.evidence.clear()
        self.claims.clear()
        self.failed_targets.clear()

    async def finalize(self, target, action, *args):
        try:
            await self.writer.run(action, *args)
        except sqlite3.Error:
            # The same audit store serves every target. No other dispatch is
            # safe until the failed transition has been reconciled.
            self.failed_targets.add(target)
            raise

    async def verify_storage(self):
        if self.failed_targets:
            # One bounded pass per admission, even when several targets failed.
            await self.reconcile(next(iter(self.failed_targets)))
            if self.failed_targets:
                raise sqlite3.OperationalError("Operation recovery pending.")

    def dispatched(self, target, operation, executor, manager, thread, request):
        self.claims[(target, operation)] = (executor, manager.epoch, ref(manager), thread, ref(request))

    def resolved(self, target, operation):
        # The native resolver may already have popped this request. Hold only
        # weak references, so a vanished request or reused key proves nothing.
        ident = target, operation
        claim = self.claims.get(ident)
        if not claim:
            return
        executor, epoch, lookup, thread, original = claim
        manager = lookup()
        state = manager and manager.states.get(thread)
        request = original()
        if (
            not state
            or not request
            or state.pending.get(request.key, request) is not request
            or not request.submitted
            or request.operation_id != operation
            or manager.epoch != epoch
        ):
            return
        self.claims.pop(ident)
        self.evidence[ident] = Transition(target, operation, executor, epoch, "interaction", "confirmed")
        self.wake.set()

    def disconnected(self, target):
        for ident, claim in tuple(self.claims.items()):
            if ident[0] == target:
                self.claims.pop(ident)
                self.evidence[ident] = Transition(*ident, claim[0], claim[1], "interaction", "unknown")
        if self.evidence:
            self.wake.set()

    def candidates(self, target=None):
        """Take a bounded read-only snapshot, never a lease to dispatch."""
        pending = [row for row in self.evidence.values() if target is None or row.target == target]
        operation_filter = "" if target is None else " AND target_id=?"
        batch_filter = "" if target is None else " AND m.target_id=?"
        params = () if target is None else (target,)
        limit = CHECK_LIMIT + len(self.active)
        with self.repo.db() as db:
            rows = db.execute(
                """SELECT target_id,operation_id,executor_id,origin_epoch,state FROM central_operations
                   WHERE (state='submitting' OR (action='interaction'
                          AND state='awaiting_confirmation' AND updated_at<=?))"""
                + operation_filter
                + " LIMIT ?",
                (time() - CONFIRMATION_SECONDS, *params, limit),
            )
            for row in rows:
                if (
                    row["executor_id"] not in self.active
                    and (row["target_id"], row["operation_id"]) not in self.evidence
                ):
                    pending.append(Transition(*row, "unknown"))
            rows = db.execute(
                """SELECT m.target_id,m.batch_id,b.executor_id,b.origin_epoch FROM central_batch_members m
                   JOIN central_batches b USING(target_id,batch_id) WHERE m.decision='pending'"""
                + batch_filter
                + " GROUP BY m.target_id,m.batch_id LIMIT ?",
                (*params, limit),
            )
            for row in rows:
                if row["executor_id"] not in self.active:
                    pending.append(Transition(*row, "pending", "skipped"))
        return pending[:CHECK_LIMIT]

    @staticmethod
    def settle(db, candidates):
        now = time()
        for row in candidates:
            if row.previous == "pending":
                db.execute(
                    """UPDATE central_batch_members SET decision='skipped',updated_at=?
                       WHERE target_id=? AND batch_id=? AND decision='pending'
                       AND EXISTS (SELECT 1 FROM central_batches WHERE target_id=? AND batch_id=?
                                   AND executor_id=? AND origin_epoch=?)""",
                    (now, row.target, row.operation, row.target, row.operation, row.executor, row.epoch),
                )
            elif row.previous == "interaction":
                # Only live, positively matched native evidence can promote
                # an unknown. Keep the separate review timestamp intact.
                db.execute(
                    """UPDATE central_operations SET state=?,updated_at=?
                       WHERE target_id=? AND operation_id=? AND action='interaction'
                       AND executor_id=? AND origin_epoch=?
                       AND (state IN ('submitting','awaiting_confirmation')
                            OR (state='unknown' AND ?='confirmed'))""",
                    (row.outcome, now, row.target, row.operation, row.executor, row.epoch, row.outcome),
                )
            else:
                db.execute(
                    """UPDATE central_operations SET state='unknown',updated_at=? WHERE target_id=?
                       AND operation_id=? AND executor_id IS ? AND origin_epoch IS ? AND state=?
                       AND (state='submitting' OR action='interaction')""",
                    (now, row.target, row.operation, row.executor, row.epoch, row.previous),
                )

    async def reconcile(self, target=None):
        candidates = self.candidates(target)
        if not candidates:
            self.failed_targets.discard(target)
            return
        try:
            await self.writer.run(self.settle, candidates)
        except sqlite3.Error:
            self.failed_targets.update(row.target for row in candidates)
            raise
        for row in candidates:
            ident = row.target, row.operation
            if self.evidence.get(ident) is row:
                self.evidence.pop(ident)
        if len(candidates) == CHECK_LIMIT:
            self.wake.set()
        elif target in self.failed_targets and not self.candidates(target):
            self.failed_targets.discard(target)

    async def maintain(self):
        while True:
            try:
                async with asyncio.timeout(10):
                    await self.wake.wait()
            except TimeoutError:
                pass
            self.wake.clear()
            try:
                await self.reconcile()
            except sqlite3.Error:
                # Keep all evidence for the next pass. Admission also runs
                # reconciliation and fails closed if storage remains broken.
                continue
