"""Pinned SSH transport to an existing Codex App Server control socket."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import shlex
import socket
from base64 import b64encode
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import asyncssh
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import InvalidHandshake

from ..domain import Conflict
from ..transport import AppServerTransport, HistoryChannelRetiring, TransportFailure, connect_websocket

# The library INFO/debug records include remote identities and paths. The RC
# logger exposes only the fixed error categories from TransportFailure.
logging.getLogger("asyncssh").setLevel(logging.CRITICAL + 1)

WINDOWS_DEFAULT_SOCKET = "windows-default"
# CMD resolves both the standalone .exe and npm's .cmd, without AutoRun output in the byte stream.
WINDOWS_CODEX_COMMAND = "cmd.exe /d /c codex"
WINDOWS_PROXY_COMMAND = f"{WINDOWS_CODEX_COMMAND} app-server proxy"
WINDOWS_VERSION_COMMAND = f"{WINDOWS_CODEX_COMMAND} --version"
WINDOWS_DAEMON_VERSION_COMMAND = f"{WINDOWS_CODEX_COMMAND} app-server daemon version"
WINDOWS_DAEMON_START_COMMAND = f"{WINDOWS_CODEX_COMMAND} app-server daemon start"
# The CLI's version command can fail for reasons other than a missing socket.
# Inspect only the standard profile path and return a fixed marker. FileExists
# and Test-Path can hide access errors. The .NET API reports them separately.
_WINDOWS_MISSING_SOCKET = r"""
$ErrorActionPreference = 'Stop'
$profilePath = [Environment]::GetFolderPath('UserProfile')
if ($profilePath -notmatch '^[A-Za-z]:\\') { exit 1 }
$directory = [IO.FileAttributes]::Directory
$reparse = [IO.FileAttributes]::ReparsePoint
$attributes = [IO.File]::GetAttributes($profilePath)
if (-not ($attributes -band $directory) -or ($attributes -band $reparse)) { exit 1 }
$path = Join-Path $profilePath '.codex'
if ($env:CODEX_HOME -and
    -not [string]::Equals($env:CODEX_HOME, $path, [StringComparison]::OrdinalIgnoreCase)) { exit 1 }
foreach ($segment in @('', 'app-server-control', 'app-server-control.sock')) {
    if ($segment) { $path = Join-Path $path $segment }
    try {
        $attributes = [IO.File]::GetAttributes($path)
    } catch {
        $cause = $_.Exception.GetBaseException()
        if ($cause -is [IO.FileNotFoundException] -or $cause -is [IO.DirectoryNotFoundException]) {
            [Console]::WriteLine('missing')
            exit 0
        }
        exit 1
    }
    if ($segment -eq 'app-server-control.sock' -or
        -not ($attributes -band $directory) -or ($attributes -band $reparse)) { exit 1 }
}
exit 1
"""
# Encode the constant script for the two Windows command parsers. No request
# data, home path, account name or credentials are interpolated.
WINDOWS_SOCKET_PROBE_COMMAND = (
    "cmd.exe /d /c powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand "
    + b64encode(_WINDOWS_MISSING_SOCKET.encode("utf-16-le")).decode("ascii")
)
SSH_COMMAND_OUTPUT_LIMIT = 4096
LINUX_DEFAULT_SOCKET_SUFFIX = "/.codex/app-server-control/app-server-control.sock"
# Two literal commands only, never interpolate a request's path, arguments,
# credentials or identity. The probe fails closed on custom homes, existing
# sockets, inaccessible directories and unexpected aliases. Codex's native
# per-UID temporary alias can be dangling after a machine reboot.
_LINUX_MISSING_SOCKET = r"""
owned_dir() {
    [ -d "$1" ] && [ ! -L "$1" ] && [ -O "$1" ] && [ -x "$1" ] && [ -w "$1" ] || return 1
    mode=$(stat -c %a "$1") || return 1
    [ "$((0$mode & 022))" -eq 0 ]
}
base="$HOME/.codex"
dir="$base/app-server-control"
sock="$dir/app-server-control.sock"
uid=$(id -u) || exit 1
case "$uid" in ''|*[!0-9]*|0) exit 1 ;; esac
[ -n "$HOME" ] && [ "${CODEX_HOME:-$base}" = "$base" ] || exit 1
owned_dir "$HOME" && owned_dir "$base" || exit 1
[ ! -L "$dir" ] || exit 1
if [ -e "$dir" ]; then
    owned_dir "$dir" || exit 1
fi
[ ! -e "$sock" ] || exit 1
if [ -L "$sock" ]; then
    runtime="/tmp/codex-daemon-$uid"
    link=$(readlink "$sock") || exit 1
    case "$link" in "$runtime/"*) ;; *) exit 1 ;; esac
    tail=${link#"$runtime/"}
    [ "${#tail}" -eq 64 ] || exit 1
    case "$tail" in *[!0-9a-f]*) exit 1 ;; esac
    [ ! -L "$runtime" ] || exit 1
    if [ -e "$runtime" ]; then
        owned_dir "$runtime" || exit 1
    fi
    [ ! -L "$link" ] && [ ! -e "$link" ] || exit 1
fi
"""
LINUX_SOCKET_PROBE_COMMAND = "sh -c " + shlex.quote(_LINUX_MISSING_SOCKET + r'''printf '%s\n' "$sock"''')
LINUX_DAEMON_START_COMMAND = "sh -c " + shlex.quote(
    _LINUX_MISSING_SOCKET
    + r"""
if ! command -v codex >/dev/null 2>&1; then
    PATH="$PATH:$HOME/.local/bin:$HOME/.npm-global/bin:$base/packages/standalone/current/bin:$base/packages/standalone/current"
    export PATH
fi
exec codex app-server daemon start
"""
)


@dataclass(frozen=True)
class SSHEndpoint:
    """Canonical address, login and Unix socket used for exact matching."""

    address: str
    port: int
    username: str
    socket_path: str

    def __post_init__(self):
        self._validate_identity()
        path = PurePosixPath(self.socket_path)
        if (
            not path.is_absolute()
            or str(path) != self.socket_path
            or ".." in path.parts
            or self.socket_path.startswith("//")
            or self.socket_path == "/"
            or len(self.socket_path.encode()) > 107
            or any(ord(char) < 32 for char in self.socket_path)
        ):
            raise ValueError("Invalid approved Unix socket path")

    def _validate_identity(self):
        address = ipaddress.ip_address(self.address)
        if (
            str(address) != self.address
            or address.is_unspecified
            or address.is_multicast
            or getattr(address, "scope_id", None)
        ):
            raise ValueError("Invalid approved address")
        if (
            not 1 <= self.port <= 65535
            or self.username == "root"
            or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]{0,63}", self.username)
        ):
            raise ValueError("Invalid approved endpoint identity")


@dataclass(frozen=True)
class ApprovedSSHBinding(SSHEndpoint):
    host_public_key: str
    # Set by TargetRegistry only on the live, service-account transport.
    service_uid: int | None = field(default=None, kw_only=True)

    def __post_init__(self):
        if self.windows:
            self._validate_identity()
            if self.username != self.username.lower():
                raise ValueError("Invalid Windows default control socket identity")
        else:
            super().__post_init__()
        key = asyncssh.import_public_key(self.host_public_key)
        if key.get_algorithm() != "ssh-ed25519":
            raise ValueError("M2 requires an explicitly approved Ed25519 host key")

    @property
    def windows(self):
        return self.socket_path == WINDOWS_DEFAULT_SOCKET

    @classmethod
    def windows_default(cls, address, port, username, host_public_key):
        if not username.isascii():
            raise ValueError("Windows SSH requires a local account name")
        username = username.lower()
        # One binding per pinned Windows host also covers account aliases and renames.
        return cls(address, port, username, WINDOWS_DEFAULT_SOCKET, host_public_key)


@dataclass(frozen=True)
class PasswordAuth:
    secret: str = field(repr=False)


@dataclass(frozen=True)
class KeyAuth:
    key: asyncssh.SSHKey = field(repr=False)


async def open_pinned_ssh(binding: ApprovedSSHBinding, credential: PasswordAuth | KeyAuth):
    """Authenticate the transport and verify the service UID before any PTY or Socket."""
    host_key = asyncssh.import_public_key(binding.host_public_key)
    options = {
        "known_hosts": ([host_key], [], []),
        "config": None,
        "agent_path": None,
        "client_keys": None,
        "kbdint_auth": False,
        "gss_host": None,
        "gss_auth": False,
        "gss_kex": False,
        "host_based_auth": False,
        "login_timeout": 5,
        "connect_timeout": 5,
        # Keep the authenticated transport alive through idle NATs
        # and bound detection of a half-open SSH connection.
        "keepalive_interval": 15,
        "keepalive_count_max": 3,
    }
    if isinstance(credential, PasswordAuth):
        options.update(password=credential.secret, preferred_auth=["password"], public_key_auth=False)
    else:
        options.update(client_keys=[credential.key], preferred_auth=["publickey"], password_auth=False)
    ssh = await asyncssh.connect(binding.address, port=binding.port, username=binding.username, **options)
    if binding.service_uid is not None:
        try:
            result = await SSHAppServerTransport._fixed_command(ssh, "/usr/bin/id -u")
            if not result or result[0] != 0 or result[1].strip() != str(binding.service_uid).encode():
                raise TransportFailure("authorization_changed", retryable=False)
        except BaseException:
            ssh.abort()
            raise
    return ssh


class _AppServerBridge:
    """One SSH channel bridged to a private WebSocket without a listening port."""

    def __init__(self):
        self._channel: asyncssh.SSHWriter | None = None
        self._local: asyncio.StreamWriter | None = None
        self._websocket: ClientConnection | None = None
        self._pumps: list[asyncio.Task] = []

    async def _bridge(self, remote, channel):
        # Adapt the authenticated stream to websockets without a listening port.
        self._channel = channel
        ws_sock, bridge_sock = socket.socketpair()
        try:
            local, self._local = await asyncio.open_connection(sock=bridge_sock)
            self._pumps = [
                asyncio.create_task(self._pipe(local, channel)),
                asyncio.create_task(self._pipe(remote, self._local)),
            ]
            self._websocket = await connect_websocket(ws_sock)
        except BaseException:
            ws_sock.close()
            if self._local is None:
                bridge_sock.close()
            else:
                self._local.close()
                self._local = None
            channel.close()
            self._channel = None
            for task in self._pumps:
                task.cancel()
            await asyncio.gather(*self._pumps, return_exceptions=True)
            self._pumps.clear()
            raise
        return self._websocket

    @staticmethod
    async def _windows_stream(ssh):
        process = await ssh.create_process(
            WINDOWS_PROXY_COMMAND, encoding=None, request_pty=False, stderr=asyncssh.DEVNULL
        )
        return process.stdout, process.stdin

    async def _windows_proxy(self, ssh):
        async with asyncio.timeout(5):
            return await self._bridge(*await self._windows_stream(ssh))

    async def _pipe(self, reader, writer) -> None:
        try:
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
            if writer.can_write_eof():
                writer.write_eof()
            else:
                writer.close()
        except asyncio.CancelledError:
            raise
        except Exception:
            # Do not log SSH errors, which can include target paths or identity.
            writer.close()
            if self._local:
                self._local.close()
            if self._channel:
                self._channel.close()

    async def _close_bridge(self, *, ssh: asyncssh.SSHClientConnection | None = None) -> None:
        ws, self._websocket = self._websocket, None
        channel, self._channel = self._channel, None
        local, self._local = self._local, None
        pumps, self._pumps = self._pumps, []
        try:
            if ws:
                await ws.close()
        finally:
            if channel:
                channel.close()
            if local:
                local.close()
            if ssh:
                ssh.close()
            for task in pumps:
                task.cancel()
            await asyncio.gather(*pumps, return_exceptions=True)
            try:
                async with asyncio.timeout(2):
                    await asyncio.gather(
                        *(writer.wait_closed() for writer in (channel, local, ssh) if writer is not None),
                        return_exceptions=True,
                    )
            except TimeoutError:
                if ssh:
                    ssh.abort()


class SSHAppServerTransport(_AppServerBridge):
    """Single-use connection to precisely one approved App Server socket."""

    def __init__(
        self,
        binding: ApprovedSSHBinding,
        credential: PasswordAuth | KeyAuth,
        *,
        authorize_start: Callable[[], None] | None = None,
    ):
        super().__init__()
        self.binding = binding
        self.progress = None
        self._authorize_start = authorize_start
        self._credential: PasswordAuth | KeyAuth | None = credential
        self._ssh: asyncssh.SSHClientConnection | None = None
        self._history: _HistoryTransport | None = None

    def _history_ssh(self) -> asyncssh.SSHClientConnection:
        ws, ssh = self._websocket, self._ssh
        if ws is None or ws.close_code is not None or ssh is None or ssh.is_closed():
            raise TransportFailure("ssh_connection")
        return ssh

    def history_transport(self) -> AppServerTransport:
        """Reserve one history channel without authenticating or starting a daemon."""
        self._history_ssh()
        if self._history is not None:
            if self._history._closed:
                raise HistoryChannelRetiring(self._history.released)
            raise TransportFailure("history_channel_busy")
        self._history = _HistoryTransport(self)
        return self._history

    async def connect(self) -> ClientConnection:
        credential, self._credential = self._credential, None
        if credential is None:
            raise TransportFailure("credential_required", retryable=False)
        binding = self.binding
        stage = "ssh_connection"
        try:
            self._ssh = await open_pinned_ssh(binding, credential)
            self.progress = "checking"
            if binding.windows:
                stage = "ssh_windows_proxy_unavailable"
                return await self._connect_windows(self._ssh)
            stage = "ssh_socket_unavailable"
            remote, channel = await self._open_linux_socket(self._ssh)
            stage = "codex_handshake"
            return await self._bridge(remote, channel)
        except asyncssh.HostKeyNotVerifiable:
            await self.close()
            raise TransportFailure("ssh_host_identity", retryable=False) from None
        except asyncssh.PermissionDenied:
            await self.close()
            raise TransportFailure("ssh_authentication", retryable=False) from None
        except asyncssh.ChannelOpenError as exc:
            await self.close()
            retryable = stage == "ssh_socket_unavailable" and exc.code == asyncssh.OPEN_CONNECT_FAILED
            raise TransportFailure(stage, retryable=retryable) from None
        except TransportFailure:
            await self.close()
            raise
        except (InvalidHandshake, OSError, TimeoutError, asyncssh.Error) as exc:
            await self.close()
            io_failure = isinstance(exc, (OSError, asyncssh.ConnectionLost)) or (
                isinstance(exc, InvalidHandshake) and isinstance(exc.__cause__, (EOFError, OSError))
            )
            retryable = io_failure and stage in {
                "ssh_connection",
                "ssh_socket_unavailable",
                "codex_handshake",
            }
            raise TransportFailure(stage, retryable=retryable) from None
        except BaseException:
            await self.close()
            raise

    async def _connect_windows(self, ssh):
        try:
            return await self._windows_proxy(ssh)
        except asyncssh.ChannelOpenError:
            raise
        except (InvalidHandshake, OSError, TimeoutError, asyncssh.Error):
            diagnostic = await self._diagnose_windows(ssh)
            if diagnostic != "ssh_windows_daemon_unverified" or self._authorize_start is None:
                raise TransportFailure(diagnostic, retryable=False) from None
            probe = await self._fixed_command(ssh, WINDOWS_SOCKET_PROBE_COMMAND)
            if probe not in {(0, b"missing\r\n"), (0, b"missing\n")}:
                raise TransportFailure(diagnostic, retryable=False) from None
        self._check_start_authorization()
        self.progress = "starting"
        started = await self._fixed_command(ssh, WINDOWS_DAEMON_START_COMMAND, timeout=10)
        self._check_start_authorization()
        self.progress = "checking"
        if started is None or started[0] != 0:
            raise TransportFailure("ssh_windows_daemon_start_failed", retryable=False)
        try:
            return await self._windows_proxy(ssh)
        except (InvalidHandshake, OSError, TimeoutError, asyncssh.Error):
            raise TransportFailure("ssh_windows_daemon_start_failed", retryable=False) from None

    async def open_project_sftp(self):
        """Open the file subsystem on the already authenticated target connection."""
        if self._ssh is None or self._ssh.is_closed():
            raise ConnectionError("SSH connection unavailable")
        return await self._ssh.start_sftp_client()

    async def _open_linux_socket(self, ssh: asyncssh.SSHClientConnection):
        binding = self.binding
        try:
            async with asyncio.timeout(5):
                return await ssh.open_unix_connection(binding.socket_path, encoding=None)
        except asyncssh.ChannelOpenError as failure:
            if (
                failure.code != asyncssh.OPEN_CONNECT_FAILED
                or self._authorize_start is None
                or binding.socket_path != f"/home/{binding.username}{LINUX_DEFAULT_SOCKET_SUFFIX}"
            ):
                raise
            probe = await self._fixed_command(ssh, LINUX_SOCKET_PROBE_COMMAND)
            if probe != (0, (binding.socket_path + "\n").encode()):
                raise
        # Recheck ownership/device/credential authorization immediately before
        # the only mutating command and before retrying the original socket.
        self._check_start_authorization()
        self.progress = "starting"
        await self._fixed_command(ssh, LINUX_DAEMON_START_COMMAND, timeout=10)
        self._check_start_authorization()
        self.progress = "checking"
        try:
            async with asyncio.timeout(3):
                return await ssh.open_unix_connection(binding.socket_path, encoding=None)
        except (asyncssh.Error, OSError, TimeoutError):
            raise TransportFailure("ssh_daemon_start_failed", retryable=False) from None

    def _check_start_authorization(self):
        if self._authorize_start is None:
            raise TransportFailure("authorization_changed", retryable=False)
        try:
            self._authorize_start()
        except (Conflict, PermissionError, KeyError, ValueError):
            raise TransportFailure("authorization_changed", retryable=False) from None

    @staticmethod
    async def _fixed_command(
        ssh: asyncssh.SSHClientConnection, command: str, *, timeout: int = 3
    ) -> tuple[int, bytes] | None:
        process = None
        try:
            async with asyncio.timeout(timeout):
                process = await ssh.create_process(
                    command, encoding=None, request_pty=False, stdin=asyncssh.DEVNULL, stderr=asyncssh.DEVNULL
                )
                output = bytearray()
                while data := await process.stdout.read(SSH_COMMAND_OUTPUT_LIMIT + 1 - len(output)):
                    output.extend(data)
                    if len(output) > SSH_COMMAND_OUTPUT_LIMIT:
                        return None
                await process.wait_closed()
                if process.exit_status is not None and process.exit_status >= 0:
                    return process.exit_status, bytes(output)
        except (OSError, TimeoutError, asyncssh.Error):
            pass
        finally:
            if process is not None:
                process.close()
        return None

    async def _diagnose_windows(self, ssh: asyncssh.SSHClientConnection) -> str:
        generic = "ssh_windows_proxy_unavailable"
        version = await self._fixed_command(ssh, WINDOWS_VERSION_COMMAND)
        if version is None:
            return generic
        if version[0] != 0:
            return "ssh_windows_codex_unavailable"
        if not any(line.lstrip().startswith(b"codex-cli ") for line in version[1].splitlines()):
            return generic
        daemon = await self._fixed_command(ssh, WINDOWS_DAEMON_VERSION_COMMAND)
        if daemon is None:
            return generic
        if daemon[0] != 0:
            return "ssh_windows_daemon_unverified"
        try:
            status = json.loads(daemon[1])
        except (ValueError, RecursionError):
            return generic
        if isinstance(status, dict) and status.get("status") == "running":
            return "ssh_windows_proxy_handshake"
        return generic

    async def close(self) -> None:
        self._credential = None
        self._authorize_start = None
        ssh, self._ssh = self._ssh, None
        try:
            if self._history is not None:
                await self._history.close()
        finally:
            await self._close_bridge(ssh=ssh)


class _HistoryTransport(_AppServerBridge):
    """Single-use channel to the parent's endpoint, without any recovery commands."""

    def __init__(self, owner: SSHAppServerTransport):
        super().__init__()
        self._owner = owner
        self._opening: asyncio.Task[ClientConnection] | None = None
        self._closing = asyncio.Lock()
        self.released = asyncio.Event()
        self._closed = False

    async def _open(self, ssh: asyncssh.SSHClientConnection, binding: ApprovedSSHBinding) -> ClientConnection:
        if self._closed:
            raise TransportFailure("ssh_connection")
        stage = "ssh_windows_proxy_unavailable" if binding.windows else "ssh_socket_unavailable"
        try:
            if binding.windows:
                remote, channel = await self._windows_stream(ssh)
            else:
                remote, channel = await ssh.open_unix_connection(binding.socket_path, encoding=None)
            if self._closed:
                channel.close()
                raise TransportFailure("ssh_connection")
            stage = "codex_handshake"
            return await self._bridge(remote, channel)
        except (InvalidHandshake, OSError, asyncssh.Error):
            raise TransportFailure(stage) from None

    async def connect(self) -> ClientConnection:
        if self._closed:
            raise TransportFailure("ssh_connection")
        if self._opening is not None or self._websocket is not None:
            raise TransportFailure("history_channel_busy")
        owner = self._owner
        try:
            # Parent shutdown can cancel this handshake without cancelling the RPC caller.
            ssh = owner._history_ssh()
            self._opening = asyncio.create_task(self._open(ssh, owner.binding))
            async with asyncio.timeout(5):
                ws = await asyncio.shield(self._opening)
            self._opening = None
            if self._closed or owner._history_ssh() is not ssh:
                raise TransportFailure("ssh_connection")
            return ws
        except TimeoutError:
            await self.close()
            raise TransportFailure("codex_handshake") from None
        except asyncio.CancelledError:
            await self.close()
            if asyncio.current_task().cancelling():
                raise
            raise TransportFailure("ssh_connection") from None
        except BaseException:
            await self.close()
            raise

    def _release(self, task=None):
        if task is not None and not task.cancelled():
            task.exception()
        self._opening = None
        if self._owner._history is self:
            self._owner._history = None
        self.released.set()

    async def close(self) -> None:
        async with self._closing:
            if self._owner._history is not self:
                return
            opening = self._opening
            pending = opening is not None and not opening.done()
            # SSH channel-open cannot be withdrawn. Keep the slot until a late
            # confirmation supplies the writer to close, or the parent shuts down.
            if pending and self._channel is None and self._owner._ssh is not None:
                if not self._closed:
                    self._closed = True
                    opening.add_done_callback(self._release)
                return
            self._closed = True
            try:
                if pending:
                    opening.cancel()
                    await asyncio.gather(opening, return_exceptions=True)
            finally:
                try:
                    await self._close_bridge()
                finally:
                    self._release()
