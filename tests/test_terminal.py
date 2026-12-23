"""Isolated PTY startup and binary bridge regressions."""

import asyncio
from base64 import b64decode, b64encode
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from codex_rc.central.terminal import Refused, bridge, start_pty, startup


class TerminalTests(unittest.IsolatedAsyncioTestCase):
    def test_windows_literal_absolute_directory(self):
        for path in (r"D:\空 格\foo & bar\$(no);'[]", r"\\server\share\中文", "C:/work"):
            command, marker = startup(path, True)
            self.assertTrue(command.startswith("powershell.exe -NoLogo -NoProfile -NoExit -EncodedCommand "))
            script = b64decode(command.split()[-1], validate=True).decode("utf-16le")
            self.assertNotIn(path, script)
            self.assertIn(b64encode(path.encode()).decode(), script)
            self.assertIn("Set-Location -LiteralPath", script)
            self.assertIn(marker.decode(), script)
        for path in (
            None,
            "C:relative",
            r"\rooted",
            r"\\?\C:\device",
            r"\\.\pipe\test",
            "/unix",
            "C:/a\nb",
            "C:/" + "x" * 3500,
        ):
            with self.assertRaises(Refused):
                startup(path, True)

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

    async def test_fallback_reports_actual_login_directory_and_fixed_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "登录 目录"
            base.mkdir()
            file = base / "file"
            file.touch()
            denied = base / "private"
            denied.mkdir(mode=0)

            async def create(command, **options):
                return await asyncio.create_subprocess_shell(
                    command,
                    cwd=base,
                    env={"SHELL": "/bin/sh", "PATH": os.defpath},
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )

            ssh = Mock(create_process=create)
            body = Mock(defaultDirectory=False, cols=80, rows=24)
            cases = [
                (None, "未提供"),
                ("relative", "格式无效"),
                (str(file), "不是目录"),
                (str(base / "missing"), "不存在"),
            ]
            if os.geteuid():
                cases.append((str(denied), "没有权限"))
            for path, expected in cases:
                with self.subTest(path=path):
                    proc, actual, reason = await asyncio.wait_for(start_pty(ssh, body, path, False), 3)
                    output, _ = await asyncio.wait_for(proc.communicate(b"pwd\nexit\n"), 3)
                    self.assertEqual(output.strip(), os.fsencode(base))
                    self.assertEqual(actual, str(base))
                    self.assertIn(expected, reason)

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
