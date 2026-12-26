"""No external accounts or persistent user sockets: use a disposable tmux server only."""

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from codex_rc.server.ssh_connector import SSHEndpoint
from codex_rc.server.terminal import Refused, bridge, start_pty
from codex_rc.server.terminal_mux import Managed, discover, namespace


class TerminalMuxTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.body = SimpleNamespace(
            targetId="host",
            threadId="thread",
            epoch="e",
            cols=80,
            rows=24,
            defaultDirectory=False,
            slot=0,
            instance=None,
        )
        self.owner = SimpleNamespace(user_id="owner", workspace_id="workspace")
        self.binding = SSHEndpoint("192.0.2.1", 22, "user", "/tmp/fixture")
        self.account = ("synthetic", "native")
        self.space = self.scope()

    def scope(self):
        return namespace(bytes(32), self.owner, self.binding, self.body, self.account)

    def test_scope_is_stable_and_bound(self):
        self.body.epoch = "new"
        self.assertEqual(self.space, self.scope())
        for field, obj in [
            ("targetId", self.body),
            ("threadId", self.body),
            ("user_id", self.owner),
            ("workspace_id", self.owner),
        ]:
            old = getattr(obj, field)
            setattr(obj, field, "changed")
            self.assertNotEqual(self.space, self.scope())
            setattr(obj, field, old)
        self.account = "apiKey"
        transient = self.scope()
        self.body.epoch = "other"
        self.assertNotEqual(transient, self.scope())
        self.account = None
        with self.assertRaises(Refused):
            self.scope()

    async def test_absent_and_indeterminate_are_different(self):
        with patch("codex_rc.server.terminal_mux.control") as control:
            control.return_value = ["unsupported"]
            self.assertIsNone(await discover(None, self.space))
            control.return_value = []
            self.assertEqual(await discover(None, self.space), {})
            for output in [["ordinary"], ["1:rc1-" + "a" * 32] * 2, ["1:rc2-" + "a" * 32], ["rc2-$(false)"]]:
                control.return_value = output
                with self.assertRaises(Refused):
                    await discover(None, self.space)
            control.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                await discover(None, self.space)

    async def test_disconnect_does_not_end_managed_instance(self):
        managed = Managed.select(self.space, {}, self.body)
        ws = AsyncMock()
        process = Mock()
        process.stdout.read = lambda _: asyncio.Event().wait()
        with patch.object(Managed, "status", return_value="idle"):
            for frame in [{"type": "websocket.disconnect"}, {"text": '{"type":"close"}'}]:
                ws.receive.return_value = {"type": "websocket.receive", **frame}
                self.assertFalse(await bridge(ws, process, Mock(), managed))

            def request(instance):
                return {"type": "websocket.receive", "text": json.dumps(dict(type="end", instance=instance))}

            ws.receive.return_value = request("wrong")
            with self.assertRaises(ValueError):
                await bridge(ws, process, Mock(), managed)
            ws.receive.return_value = request(managed.instance)
            self.assertTrue(await bridge(ws, process, Mock(), managed))
            with self.assertRaises(PermissionError):
                await bridge(ws, process, Mock(side_effect=PermissionError), managed)

    @unittest.skipUnless(shutil.which("tmux") and shutil.which("script"), "tmux and util-linux required")
    async def test_private_server_detach_reopen_and_end_one(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(
                HOME=home, TMUX_TMPDIR=home, TERM="xterm-256color", SHELL="/bin/sh", PATH=os.environ["PATH"]
            )

            async def create(command, **options):
                return await asyncio.create_subprocess_exec(
                    "script",
                    "-qec",
                    command,
                    "/dev/null",
                    cwd=home,
                    env=env,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )

            @contextlib.asynccontextmanager
            async def controller(command, **options):
                proc = await asyncio.create_subprocess_shell(
                    command,
                    cwd=home,
                    env=env,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                wrapper = SimpleNamespace(stdout=proc.stdout)

                async def wait_closed():
                    wrapper.exit_status = await proc.wait()

                wrapper.wait_closed = wait_closed
                try:
                    yield wrapper
                finally:
                    await asyncio.wait_for(proc.wait(), 3)

            ssh = Mock(create_process=controller)
            pty = Mock(create_process=create)
            panes = []
            try:
                self.assertEqual(await discover(ssh, self.space), {})
                for n in [1, 2]:
                    self.body.slot = n
                    term = Managed.select(self.space, await discover(ssh, self.space), self.body)
                    proc, cwd, _ = await asyncio.wait_for(start_pty(pty, self.body, home, False, term), 5)
                    panes.append(proc)
                    self.assertEqual(cwd, home)
                    self.assertEqual(await term.status(ssh), "idle")
                    self.assertEqual((await discover(ssh, self.space))[n], term.instance)
                    if n == 1:
                        # An explicit tmux detach disconnects the attached PTY, preserving its shell.
                        proc.stdin.write(b"\x02d")
                        await asyncio.wait_for(proc.wait(), 5)
                second = term
                self.body.slot = 0
                first = Managed.select(self.space, await discover(ssh, self.space), self.body)
                self.assertTrue(first.existing)
                self.assertEqual(first.slot, 1)
                proc, _, _ = await asyncio.wait_for(start_pty(pty, self.body, home, False, first), 5)
                panes.append(proc)
                await first.end(ssh)
                self.assertEqual(await discover(ssh, self.space), {2: second.instance})
                self.body.slot = 1
                self.body.instance = first.instance
                with self.assertRaises(Refused):
                    Managed.select(self.space, {}, self.body)
                with self.assertRaises(Refused):
                    await first.end(ssh)
                await second.end(ssh)
            finally:
                for slot in (1, 2):
                    cleanup = await asyncio.create_subprocess_exec(
                        "tmux",
                        "-L",
                        f"{self.space}-{slot}",
                        "kill-server",
                        env=env,
                        stderr=asyncio.subprocess.DEVNULL,
                    )
                    await cleanup.wait()
                for proc in panes:
                    if proc.returncode is None:
                        proc.terminate()
                    await proc.wait()
