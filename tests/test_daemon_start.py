"""Bounded Linux daemon startup on an already authorized SSH connection."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

import asyncssh

from codex_rc.central.ssh_connector import (
    ApprovedSSHBinding,
    LINUX_DAEMON_START_COMMAND,
    LINUX_DEFAULT_SOCKET_SUFFIX,
    LINUX_SOCKET_PROBE_COMMAND,
    PasswordAuth,
    SSHAppServerTransport,
)
from codex_rc.transport import TransportFailure


class DaemonStartTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.binding = ApprovedSSHBinding(
            "192.0.2.1",
            22,
            "fixture",
            "/home/fixture" + LINUX_DEFAULT_SOCKET_SUFFIX,
            asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        self.authorize = Mock()
        self.transport = SSHAppServerTransport(
            self.binding, PasswordAuth("synthetic"), authorize_start=self.authorize
        )
        self.refused = asyncssh.ChannelOpenError(asyncssh.OPEN_CONNECT_FAILED, "fixture")
        self.streams = (object(), object())
        self.probe = (0, (self.binding.socket_path + "\n").encode())

    async def test_healthy_socket_does_not_run_any_command(self):
        ssh = SimpleNamespace(open_unix_connection=AsyncMock(return_value=self.streams))
        with patch.object(self.transport, "_fixed_command", new_callable=AsyncMock) as cmd:
            self.assertEqual(await self.transport._open_linux_socket(ssh), self.streams)
        cmd.assert_not_called()
        self.authorize.assert_not_called()

    async def test_absent_default_socket_starts_once_and_retries_original_path(self):
        ssh = SimpleNamespace(open_unix_connection=AsyncMock(side_effect=[self.refused, self.streams]))
        with patch.object(
            self.transport, "_fixed_command", new=AsyncMock(side_effect=[self.probe, (0, b"fixture")])
        ) as cmd:
            self.assertEqual(await self.transport._open_linux_socket(ssh), self.streams)
        self.assertEqual(
            cmd.await_args_list,
            [call(ssh, LINUX_SOCKET_PROBE_COMMAND), call(ssh, LINUX_DAEMON_START_COMMAND, timeout=10)],
        )
        self.assertEqual(self.authorize.call_count, 2)
        self.assertEqual(
            ssh.open_unix_connection.await_args_list, [call(self.binding.socket_path, encoding=None)] * 2
        )

    async def test_failed_or_mismatched_probe_never_starts(self):
        for probe in (
            None,
            (1, b""),
            (0, b"/home/other/.codex/app-server-control/app-server-control.sock\n"),
        ):
            ssh = SimpleNamespace(open_unix_connection=AsyncMock(side_effect=self.refused))
            with patch.object(self.transport, "_fixed_command", new=AsyncMock(return_value=probe)) as cmd:
                with self.assertRaises(asyncssh.ChannelOpenError):
                    await self.transport._open_linux_socket(ssh)
            cmd.assert_awaited_once_with(ssh, LINUX_SOCKET_PROBE_COMMAND)
        self.authorize.assert_not_called()

    async def test_custom_path_or_administrative_denial_does_not_probe(self):
        for binding, failure in (
            (replace(self.binding, socket_path="/tmp/fixture.sock"), self.refused),
            (self.binding, asyncssh.ChannelOpenError(asyncssh.OPEN_ADMINISTRATIVELY_PROHIBITED, "fixture")),
        ):
            transport = SSHAppServerTransport(
                binding, PasswordAuth("synthetic"), authorize_start=self.authorize
            )
            ssh = SimpleNamespace(open_unix_connection=AsyncMock(side_effect=failure))
            with patch.object(transport, "_fixed_command", new_callable=AsyncMock) as cmd:
                with self.assertRaises(asyncssh.ChannelOpenError):
                    await transport._open_linux_socket(ssh)
            cmd.assert_not_called()
        self.authorize.assert_not_called()

    async def test_revocation_after_probe_prevents_start(self):
        self.authorize.side_effect = PermissionError()
        ssh = SimpleNamespace(open_unix_connection=AsyncMock(side_effect=self.refused))
        with patch.object(self.transport, "_fixed_command", new=AsyncMock(return_value=self.probe)) as cmd:
            with self.assertRaises(TransportFailure) as caught:
                await self.transport._open_linux_socket(ssh)
        self.assertEqual(caught.exception.code, "authorization_changed")
        cmd.assert_awaited_once_with(ssh, LINUX_SOCKET_PROBE_COMMAND)
        self.assertEqual(ssh.open_unix_connection.await_count, 1)

    async def test_start_failure_does_not_repeat_or_try_other_paths(self):
        ssh = SimpleNamespace(open_unix_connection=AsyncMock(side_effect=self.refused))
        with patch.object(
            self.transport, "_fixed_command", new=AsyncMock(side_effect=[self.probe, None])
        ) as cmd:
            with self.assertRaises(TransportFailure) as caught:
                await self.transport._open_linux_socket(ssh)
        self.assertEqual(caught.exception.code, "ssh_daemon_start_failed")
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(cmd.await_count, 2)
        self.assertEqual(ssh.open_unix_connection.await_count, 2)

    async def test_start_requires_explicit_runtime_guard(self):
        transport = SSHAppServerTransport(self.binding, PasswordAuth("synthetic"))
        ssh = SimpleNamespace(open_unix_connection=AsyncMock(side_effect=self.refused))
        with patch.object(transport, "_fixed_command", new_callable=AsyncMock) as cmd:
            with self.assertRaises(asyncssh.ChannelOpenError):
                await transport._open_linux_socket(ssh)
        cmd.assert_not_called()


class LinuxCommandTests(unittest.TestCase):
    def test_fixed_shell_commands_never_execute_on_existing_or_unexpected_socket(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            directory = root / ".codex/app-server-control"
            directory.mkdir(parents=True)
            directory.parent.chmod(0o700)
            directory.chmod(0o700)
            sock = directory / "app-server-control.sock"
            bin_dir = root / ".local/bin"
            bin_dir.mkdir(parents=True)
            marker = root / "start-record"
            cli = bin_dir / "codex"
            cli.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/start-record"\n')
            cli.chmod(0o700)
            env = dict(HOME=home, PATH=str(bin_dir) + ":/usr/bin:/bin")

            def command(command, **extra):
                return subprocess.run(command, shell=True, env=env | extra, capture_output=True, text=True)

            result = command(LINUX_SOCKET_PROBE_COMMAND)
            self.assertEqual((result.returncode, result.stdout), (0, str(sock) + "\n"))
            self.assertEqual(command(LINUX_DAEMON_START_COMMAND).returncode, 0)
            self.assertEqual(marker.read_text().splitlines(), ["app-server", "daemon", "start"])
            marker.unlink()
            for setup in (lambda: sock.touch(), lambda: sock.symlink_to(root / "wrong-socket")):
                setup()
                self.assertNotEqual(command(LINUX_SOCKET_PROBE_COMMAND).returncode, 0)
                self.assertNotEqual(command(LINUX_DAEMON_START_COMMAND).returncode, 0)
                self.assertFalse(marker.exists())
                sock.unlink()
            self.assertNotEqual(command(LINUX_SOCKET_PROBE_COMMAND, CODEX_HOME=home + "/other").returncode, 0)
            self.assertNotEqual(command(LINUX_DAEMON_START_COMMAND, CODEX_HOME=home + "/other").returncode, 0)
            self.assertFalse(marker.exists())
            directory.chmod(0o770)
            self.assertNotEqual(command(LINUX_SOCKET_PROBE_COMMAND).returncode, 0)
            self.assertNotEqual(command(LINUX_DAEMON_START_COMMAND).returncode, 0)
            self.assertFalse(marker.exists())
            directory.chmod(0o700)
            # A reboot can remove the official per-UID runtime directory while
            # leaving the stable symlink. Use a synthetic UID, never modify an
            # actual daemon's runtime directory.
            fake_id = bin_dir / "id"
            fake_id.write_text("#!/bin/sh\necho 2147483646\n")
            fake_id.chmod(0o700)
            missing = Path("/tmp/codex-daemon-2147483646") / ("a" * 64)
            self.assertFalse(missing.parent.exists())
            sock.symlink_to(missing)
            self.assertEqual(command(LINUX_SOCKET_PROBE_COMMAND).stdout, str(sock) + "\n")
            self.assertEqual(command(LINUX_DAEMON_START_COMMAND).returncode, 0)
