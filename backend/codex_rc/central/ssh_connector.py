"""Internal, pinned-host App Server StreamLocal transport (M2 candidate).

No Web route constructs this transport. The binding must come from the future
approved-target registry, not from a browser request. There is no shell, TCP
forwarding listener, agent forwarding, proxy configuration, or file transfer.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import asyncssh
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import InvalidHandshake

from ..transport import TransportFailure, connect_websocket

# The library INFO/debug records include remote identities and paths. The RC
# logger exposes only the fixed error categories from TransportFailure.
logging.getLogger("asyncssh").setLevel(logging.CRITICAL + 1)


@dataclass(frozen=True)
class SSHEndpoint:
    """Canonical address, login and Unix socket used for exact matching."""

    address: str
    port: int
    username: str
    socket_path: str

    def __post_init__(self):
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


@dataclass(frozen=True)
class ApprovedSSHBinding(SSHEndpoint):
    host_public_key: str

    def __post_init__(self):
        super().__post_init__()
        key = asyncssh.import_public_key(self.host_public_key)
        if key.get_algorithm() != "ssh-ed25519":
            raise ValueError("M2 requires an explicitly approved Ed25519 host key")


@dataclass(frozen=True)
class PasswordAuth:
    secret: str = field(repr=False)


@dataclass(frozen=True)
class KeyAuth:
    key: asyncssh.SSHKey = field(repr=False)


class SSHStreamLocalTransport:
    """Single-use connection to precisely one approved App Server Unix socket."""

    def __init__(self, binding: ApprovedSSHBinding, credential: PasswordAuth | KeyAuth):
        self.binding = binding
        self._credential: PasswordAuth | KeyAuth | None = credential
        self._ssh: asyncssh.SSHClientConnection | None = None
        self._channel: asyncssh.SSHWriter | None = None
        self._local: asyncio.StreamWriter | None = None
        self._websocket: ClientConnection | None = None
        self._pumps: list[asyncio.Task] = []

    async def connect(self) -> ClientConnection:
        credential, self._credential = self._credential, None
        if credential is None:
            raise TransportFailure("credential_required", retryable=False)
        binding = self.binding
        stage = "ssh_connection"
        try:
            host_key = asyncssh.import_public_key(binding.host_public_key)
            options = {
                "known_hosts": ([host_key], [], []),
                "config": None,
                "agent_path": None,
                "client_keys": None,
                "kbdint_auth": False,
                "gss_auth": False,
                "gss_kex": False,
                "host_based_auth": False,
                "login_timeout": 5,
                "connect_timeout": 5,
            }
            if isinstance(credential, PasswordAuth):
                options.update(password=credential.secret, preferred_auth=["password"], public_key_auth=False)
            else:
                options.update(
                    client_keys=[credential.key], preferred_auth=["publickey"], password_auth=False
                )
            self._ssh = await asyncssh.connect(
                binding.address, port=binding.port, username=binding.username, **options
            )
            # This is the sole SSH channel: no arbitrary listener or session requests.
            stage = "ssh_socket_unavailable"
            async with asyncio.timeout(5):
                remote, self._channel = await self._ssh.open_unix_connection(
                    binding.socket_path, encoding=None
                )
            # An unnamed local socket pair adapts the authenticated byte stream to
            # websockets' public socket interface without exposing a local port.
            stage = "codex_handshake"
            ws_sock, bridge_sock = socket.socketpair()
            try:
                local, self._local = await asyncio.open_connection(sock=bridge_sock)
                self._pumps = [
                    asyncio.create_task(self._pipe(local, self._channel)),
                    asyncio.create_task(self._pipe(remote, self._local)),
                ]
                self._websocket = await connect_websocket(ws_sock)
            except BaseException:
                ws_sock.close()
                if self._local is None:
                    bridge_sock.close()
                raise
            return self._websocket
        except asyncssh.HostKeyNotVerifiable:
            await self.close()
            raise TransportFailure("ssh_host_identity", retryable=False) from None
        except asyncssh.PermissionDenied:
            await self.close()
            raise TransportFailure("ssh_authentication", retryable=False) from None
        except asyncssh.ChannelOpenError:
            await self.close()
            raise TransportFailure("ssh_socket_unavailable", retryable=False) from None
        except InvalidHandshake:
            await self.close()
            raise TransportFailure("codex_handshake", retryable=False) from None
        except (OSError, TimeoutError, asyncssh.Error):
            await self.close()
            raise TransportFailure(stage, retryable=False) from None
        except BaseException:
            await self.close()
            raise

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

    async def close(self) -> None:
        self._credential = None
        ws, self._websocket = self._websocket, None
        ssh, self._ssh = self._ssh, None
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
