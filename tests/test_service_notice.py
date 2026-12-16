"""Service update signals are limited to an actual switch and bound event streams."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import uvicorn

from central_catalog_fixture import CatalogFixture
from codex_rc.__main__ import ServiceServer, _staged_update
from test_commercial_runtime_events import Workspace


class PublisherSignal(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.executable = root / "codex-rc"
        self.old = root / "codex-rc.old"
        self.journal = root / "publish-transaction.json"
        self.executable.touch()

    def test_only_a_prepared_switch_of_the_running_binary(self):
        self.assertFalse(_staged_update(self.executable))
        self.journal.write_text('{"phase":"prepared"}')
        self.old.touch()
        self.assertFalse(_staged_update(self.executable))
        self.old.unlink()
        self.old.hardlink_to(self.executable)
        self.assertTrue(_staged_update(self.executable))
        for data in ('{"phase":"switching"}', "{}", "[]", "{", " " * 4097 + '{"phase":"prepared"}'):
            self.journal.write_text(data)
            self.assertFalse(_staged_update(self.executable))
        self.journal.unlink()
        self.assertFalse(_staged_update(self.executable))

    async def test_ordinary_shutdown_and_stalled_workbench(self):
        async def stalled():
            await asyncio.Event().wait()

        notice = AsyncMock(side_effect=stalled)
        server = ServiceServer(uvicorn.Config(SimpleNamespace(state=SimpleNamespace(announce_update=notice))))
        self.enterContext(patch.object(sys, "executable", str(self.executable)))
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        shutdown = self.enterContext(patch.object(uvicorn.Server, "shutdown", new_callable=AsyncMock))
        await server.shutdown()
        notice.assert_not_awaited()
        shutdown.assert_awaited_once()
        self.old.hardlink_to(self.executable)
        self.journal.write_text('{"phase":"prepared"}')
        with self.assertLogs(level="WARNING"):
            await asyncio.wait_for(server.shutdown(sockets=[]), 2)
        notice.assert_awaited_once()
        self.assertEqual(shutdown.await_count, 2)
        shutdown.assert_awaited_with(sockets=[])


class WorkbenchNotice(CatalogFixture):
    async def assert_update(self, stream):
        self.assertEqual(
            await stream.event("service.updating"), {"type": "service.updating", "schemaVersion": 2}
        )
        frame = await asyncio.wait_for(stream.outgoing.get(), 2)
        self.assertEqual(frame, {"type": "websocket.close", "code": 1012, "reason": ""})

    async def test_signal_reaches_multiple_workbenches_and_retries_but_not_passive_observers(self):
        first = Workspace(self, self.a, True)
        second = Workspace(self, self.b, True)
        passive = Workspace(self, self.a, False)
        await asyncio.gather(first.event(), second.event(), passive.event())
        await asyncio.wait_for(self.app.state.announce_update(), 2)
        await self.assert_update(first)
        await self.assert_update(second)
        self.assertFalse(passive.task.done())
        with patch.object(self.runtime, "restore_after_login") as restore:
            retry = Workspace(self, self.a, True)
            await self.assert_update(retry)
            restore.assert_not_called()
        await passive.close()
        self.assertFalse(self.app.state.central_user_watchers)
        await asyncio.wait_for(self.app.state.announce_update(), 1)
