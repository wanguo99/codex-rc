"""Private App Server transports, separate from the Web and RPC APIs."""

from __future__ import annotations

import asyncio
import os
import socket
import stat
import struct
from pathlib import Path
from typing import Protocol

from websockets.asyncio.client import ClientConnection, connect


class TransportFailure(ConnectionError):
    """Sanitized failure category suitable for target diagnostics."""

    def __init__(self, code: str, *, retryable: bool = True):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class AppServerTransport(Protocol):
    async def connect(self) -> ClientConnection: ...

    async def close(self) -> None: ...


async def connect_websocket(sock: socket.socket) -> ClientConnection:
    """Upgrade only an already connected private transport, without HTTP proxies."""
    return await connect(
        "ws://localhost/",
        sock=sock,
        proxy=None,
        max_size=32 * 1024 * 1024,
        open_timeout=5,
        close_timeout=2,
        ping_interval=15,
        ping_timeout=15,
    )


class LocalUnixTransport:
    """One connection to the current Linux user's existing daemon."""

    def __init__(self, path: Path):
        self.path = path
        self.ws: ClientConnection | None = None

    async def connect(self) -> ClientConnection:
        if self.ws is not None:
            raise TransportFailure("already_connected")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.setblocking(False)
        try:
            info = self.path.stat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid():
                raise TransportFailure("socket_identity")
            async with asyncio.timeout(5):
                await asyncio.get_running_loop().sock_connect(sock, str(self.path))
            # Check the connected peer as well as the filesystem node to avoid
            # trusting a path replaced between stat() and connect(). Linux only.
            _, uid, _ = struct.unpack(
                "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            )
            if uid != os.geteuid():
                raise TransportFailure("socket_identity")
            self.ws = await connect_websocket(sock)
            return self.ws
        except BaseException:
            sock.close()
            raise

    async def close(self) -> None:
        ws, self.ws = self.ws, None
        if ws is not None:
            await ws.close()
