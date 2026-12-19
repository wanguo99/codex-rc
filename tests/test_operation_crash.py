"""Crash a synthetic native dispatcher in a separate process with a private database."""

import asyncio
from contextlib import nullcontext
import multiprocessing
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from codex_rc.central.controls import OperationBody
from codex_rc.central.operation_execution import OperationExecutor
from codex_rc.central.operation_journal import CentralOperations
from codex_rc.central.registry import TargetRegistry
from codex_rc.central.repository import CentralRepository
from test_commercial_writes_receipts import WriteFixture
from test_sessions import T


def crash_at(path, key, owner, target, scope, data, point, marker):
    journal = CentralOperations(TargetRegistry(CentralRepository(path)), key)

    def stop(stage):
        if point == stage:
            os._exit(73)

    class Manager:
        epoch = scope.epoch

        async def resume_saved(self, thread, *, before_send):
            stop("before_send")
            before_send()
            with marker.open("ab") as stream:
                stream.write(b"1")
            stop("sent")

    entry = SimpleNamespace(
        manager=Manager(), rpc=SimpleNamespace(check_dispatch=lambda check: nullcontext())
    )

    def read(*args):
        stop("registered")
        return entry

    executor = OperationExecutor(SimpleNamespace(reader=read), journal, key)
    executor.principals[entry.manager] = scope
    finish = journal.finish

    def commit(db, *args):
        finish(db, *args)
        stop("before_commit")

    journal.finish = commit
    executor.scope = AsyncMock(return_value=scope)
    asyncio.run(executor.execute(owner, target, T, "resume", OperationBody(**data), scope=scope))
    stop("committed")


class CrashTests(WriteFixture):
    async def test_process_loss_never_replays_or_downgrades(self):
        journal = self.app.state.operation_journal
        scope = await self.app.state.operation_executor.scope(self.identity, self.target)
        for point in ("registered", "before_send", "sent", "before_commit", "committed"):
            with self.subTest(point=point):
                data = self.body()
                marker = self.repo.path.parent / point
                process = multiprocessing.get_context("spawn").Process(
                    target=crash_at,
                    args=(
                        self.repo.path,
                        journal.key,
                        self.identity,
                        self.target,
                        scope,
                        data,
                        point,
                        marker,
                    ),
                )
                process.start()
                try:
                    await asyncio.to_thread(process.join, 15)
                    self.assertEqual(process.exitcode, 73)
                finally:
                    if process.is_alive():
                        process.kill()
                        process.join()
                    process.close()
                journal.recovery.restart()
                outcome = "confirmed" if point == "committed" else "unknown"
                record = await self.a.post(self.thread + "/resume", json=data)
                self.assertEqual(record.json()["state"], outcome, record.text)
                self.assertFalse(self.calls("thread/resume"))
                self.assertEqual(
                    marker.read_bytes() if marker.exists() else b"",
                    b"" if point in ("registered", "before_send") else b"1",
                )
                if outcome == "unknown":
                    self.assertTrue(
                        (await self.a.post(self.record_path(data) + "/review")).json()["reviewed"]
                    )

    async def test_cancel_boundaries(self):
        journal = self.app.state.operation_journal
        for point in ("registered", "before_send", "sent", "before_commit"):
            with self.subTest(point=point):
                data = self.body()
                calls = []

                def stop(stage):
                    if stage == point:
                        raise asyncio.CancelledError()

                async def resume(thread, *, before_send):
                    stop("before_send")
                    before_send()
                    calls.append(thread)
                    stop("sent")

                dispatch = self.app.state.operation_executor._dispatch

                async def start(*args):
                    stop("registered")
                    return await dispatch(*args)

                finish = journal.recovery.finalize

                async def finalize(*args):
                    stop("before_commit")
                    return await finish(*args)

                with (
                    patch.object(self.entry.manager, "resume_saved", resume),
                    patch.object(self.app.state.operation_executor, "_dispatch", start),
                    patch.object(journal.recovery, "finalize", finalize),
                ):
                    with self.assertRaises(asyncio.CancelledError):
                        await self.app.state.operation_executor.execute(
                            self.identity, self.target, T, "resume", OperationBody(**data)
                        )
                journal.recovery.restart()
                record = await self.a.post(self.thread + "/resume", json=data)
                self.assertEqual(record.json()["state"], "unknown" if calls else "rejected", record.text)
                self.assertEqual(calls, [] if point in ("registered", "before_send") else [T])
                self.assertFalse(self.calls("thread/resume"))
                if calls:
                    self.assertTrue(
                        (await self.a.post(self.record_path(data) + "/review")).json()["reviewed"]
                    )
