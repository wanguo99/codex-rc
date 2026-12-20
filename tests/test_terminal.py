"""Isolated PTY startup and binary bridge regressions."""

import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from codex_rc.central.terminal import Refused, bridge, startup


class TerminalTests(unittest.IsolatedAsyncioTestCase):
    async def test_linux_start_directory_is_data(self):
        with tempfile.TemporaryDirectory() as directory:
            cwd = Path(directory) / "空 格 ' ; $(false) $HOME"
            cwd.mkdir()
            command, marker = startup(str(cwd), False)
            self.assertNotIn(str(cwd), command)
            process = await asyncio.create_subprocess_shell(
                command,
                env={"SHELL": "/bin/sh", "PATH": os.defpath},
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            output, _ = await asyncio.wait_for(process.communicate(b"pwd\nexit\n"), 3)
            self.assertEqual(output.splitlines(), [marker, os.fsencode(cwd)])
            for invalid in (None, "", "relative", "/bad\npath", "/nul\x00"):
                with self.assertRaises(Refused):
                    startup(invalid, False)

    async def test_bridge_drops_pending_bytes_on_revocation(self):
        ws = AsyncMock()
        ws.receive.return_value = {"type": "websocket.receive", "bytes": b"fixture"}
        process = Mock()

        async def block(_):
            await asyncio.Event().wait()

        process.stdout.read = block
        with self.assertRaises(PermissionError):
            await bridge(ws, process, Mock(side_effect=PermissionError))
        process.stdin.write.assert_not_called()
        ws.send_bytes.assert_not_awaited()

    async def test_slow_browser_has_one_outstanding_chunk(self):
        ws = AsyncMock()
        process = Mock()

        async def blocked(*_):
            await asyncio.Event().wait()

        ws.receive = blocked
        ws.send_bytes = blocked
        process.stdout.read = AsyncMock(return_value=b"x" * 32768)
        with patch("codex_rc.central.terminal.STALL", 0.02), self.assertRaises(TimeoutError):
            await bridge(ws, process, Mock())
        process.stdout.read.assert_awaited_once_with(32768)
