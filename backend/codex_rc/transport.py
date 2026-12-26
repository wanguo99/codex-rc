"""Private App Server transports, separate from the Web and RPC APIs."""

from __future__ import annotations

import asyncio
import socket
from typing import Protocol, runtime_checkable

from websockets.asyncio.client import ClientConnection, connect


class TransportFailure(ConnectionError):
    """Sanitized failure category suitable for target diagnostics."""

    def __init__(self, code: str, *, retryable: bool = True):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class HistoryChannelRetiring(TransportFailure):
    """A cancelled channel-open still owns the SSH slot until confirmation."""

    def __init__(self, released: asyncio.Event):
        super().__init__("history_channel_busy")
        self.released = released


class AppServerTransport(Protocol):
    async def connect(self) -> ClientConnection: ...

    async def close(self) -> None: ...


@runtime_checkable
class HistoryTransportFactory(Protocol):
    """Optional second channel on an already authenticated connection."""

    def history_transport(self) -> AppServerTransport: ...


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
