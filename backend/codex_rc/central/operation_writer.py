"""Bounded, complete SQLite transactions for the operation journal only."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import closing
from dataclasses import dataclass
import sqlite3
from threading import Event
from time import monotonic


@dataclass
class WriteTiming:
    queue: float = 0
    lock: float = 0
    transaction: float = 0
    wakeup: float = 0


class OperationWriter:
    """One SQLite writer. No native calls or event-loop state in a transaction."""

    max_pending = 16
    queue_timeout = 1.5
    lock_timeout = 1.5

    def __init__(self, repo):
        self.path = repo.path
        self.gate = asyncio.Lock()
        self.closing = Event()
        self.drained = asyncio.Event()
        self.drained.set()
        self.in_flight = 0
        self.timings = deque(maxlen=64)

    def _transaction(self, fn, args, kwargs, cancelled, requested, timing):
        # This dedicated connection must not hold CentralRepository.lock while
        # waiting for SQLite. A RESERVED lock permits independent readers.
        started = monotonic()
        timing.queue = started - requested
        if timing.queue >= self.queue_timeout:
            raise sqlite3.OperationalError("Operation transaction expired in queue.")

        def check():
            if cancelled.is_set() or self.closing.is_set():
                raise sqlite3.OperationalError("Operation transaction cancelled.")

        with closing(
            sqlite3.connect(self.path.absolute().as_uri() + "?mode=rw", uri=True, timeout=0.025)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            while True:
                check()
                if monotonic() - started >= self.lock_timeout:
                    raise sqlite3.OperationalError("Operation transaction lock timeout.")
                try:
                    db.execute("BEGIN IMMEDIATE")
                    break
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                        raise
            acquired = monotonic()
            timing.lock = acquired - started
            try:
                check()
                if timing.lock >= self.lock_timeout:
                    raise sqlite3.OperationalError("Operation transaction lock timeout.")
                result = fn(db, *args, **kwargs)
                check()
                db.commit()
                return result
            except BaseException:
                db.rollback()
                raise
            finally:
                timing.transaction = monotonic() - acquired

    async def run(self, fn, *args, **kwargs):
        if self.closing.is_set() or self.in_flight >= self.max_pending:
            raise sqlite3.OperationalError("Operation transaction queue unavailable.")
        requested = monotonic()
        self.in_flight += 1
        self.drained.clear()
        try:
            try:
                async with asyncio.timeout(self.queue_timeout):
                    await self.gate.acquire()
            except TimeoutError:
                raise sqlite3.OperationalError("Operation transaction queue timeout.") from None
            try:
                if self.closing.is_set():
                    raise sqlite3.OperationalError("Operation writer closed.")
                cancelled = Event()
                timing = WriteTiming()
                task = asyncio.get_running_loop().run_in_executor(
                    None, self._transaction, fn, args, kwargs, cancelled, requested, timing
                )
                try:
                    return await asyncio.shield(task)
                except asyncio.CancelledError:
                    # An executor future cannot be abandoned. Wait even through
                    # repeated cancellation so no one reuses the permit while
                    # a transaction can still commit.
                    cancelled.set()
                    while not task.done():
                        try:
                            await asyncio.shield(task)
                        except asyncio.CancelledError:
                            continue
                        except Exception:
                            break
                    if not task.cancelled():
                        task.exception()
                    raise
                finally:
                    timing.wakeup = max(
                        0.0, monotonic() - requested - timing.queue - timing.lock - timing.transaction
                    )
                    self.timings.append(timing)
            finally:
                self.gate.release()
        finally:
            self.in_flight -= 1
            if self.in_flight == 0:
                self.drained.set()

    async def close(self):
        self.closing.set()
        await self.drained.wait()
