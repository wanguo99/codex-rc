"""Owned Unix wire for isolated protocol tests; not a Codex RC target transport."""

import asyncio
import os
import socket
import stat
import struct
from pathlib import Path
from websockets.asyncio.client import ClientConnection
from codex_rc.transport import TransportFailure, connect_websocket


class LocalUnixTransport:
    """Synthetic Unix test connection."""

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
