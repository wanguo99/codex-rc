"""Isolate unbounded native item responses from subscriptions on the same SSH connection."""

from __future__ import annotations

import asyncio

from websockets.exceptions import ConnectionClosed

from ..rpc import AppServer, RpcError, is_workspace_routing_ready
from ..transport import HistoryChannelRetiring
from ..usage import Usage

ITEM_READS = frozenset({"thread/items/list", "thread/items/read"})
HISTORY_METHODS = ITEM_READS | {"initialize", "initialized", "account/read", "accountSession/list"}


class HistoryIdentityUnavailable(ConnectionError):
    """Matching native identities could not be established or retained."""


class _HistoryClient(AppServer):
    """Never attach, claim human approvals, answer requests or publish events."""

    history_only = True

    def __init__(self, transport):
        super().__init__(transport, self.observe)
        self.account_changed = False

    def observe(self, message, sequence):
        if message["method"] == "account/updated" and not is_workspace_routing_ready(message):
            self.account_changed = True

    async def send(self, msg, *, before_send=None):
        if msg.get("method") not in HISTORY_METHODS:
            raise PermissionError("Read-only history connection")
        await super().send(msg, before_send=before_send)


class TargetAppServer(AppServer):
    """One live client and at most one lazy, serial, read-only client per target."""

    def __init__(self, transport, event):
        super().__init__(transport, event)
        self._history_lock = asyncio.Lock()
        self._history: _HistoryClient | None = None

    async def _close_history(self):
        client, self._history = self._history, None
        if client is not None:
            await client.close()

    async def _open_history(self):
        if self._history and (self._history.closed.is_set() or self._history.account_changed):
            await self._close_history()
        if self.closed.is_set():
            raise ConnectionResetError("App Server disconnected")
        client = self._history
        if client is None:
            try:
                transport = self.transport.history_transport()
            except HistoryChannelRetiring as retiring:
                # The prior reader released the RPC lock, but SSH may still be
                # confirming its cancelled open. Wait only for that slot under
                # the caller's deadline. No native read has been dispatched.
                async with asyncio.timeout(5):
                    await retiring.released.wait()
                if self.closed.is_set():
                    raise ConnectionResetError("App Server disconnected")
                transport = self.transport.history_transport()
            client = self._history = _HistoryClient(transport)
            await client.connect()
            # The daemon can announce the current account during initialization.
            # Bind both clients to the same fresh identity before any item read.
            client.account_changed = False
            primary = await Usage.read_identity(self, fresh=True, allow_accountless=True)
            secondary = await Usage.read_identity(client, fresh=True, allow_accountless=True)
            if primary is None or primary != secondary or client.account_changed:
                raise HistoryIdentityUnavailable
        return client

    async def call(self, method, params, timeout=20, *, before_send=None):
        if method not in ITEM_READS:
            return await super().call(method, params, timeout, before_send=before_send)

        async with asyncio.timeout(timeout), self._history_lock:
            client = None
            try:
                client = await self._open_history()

                def current():
                    if client.account_changed:
                        raise HistoryIdentityUnavailable
                    if self.closed.is_set() or self._history is not client or client.closed.is_set():
                        raise ConnectionResetError("History connection changed")

                def authorize():
                    current()
                    if before_send:
                        before_send()

                result = await client.call(method, params, timeout, before_send=authorize)
                current()
                return result
            except RpcError:
                if client is None or client.closed.is_set():
                    await self._close_history()
                raise
            except BaseException as exc:
                # Never let a cancelled or failed read supply a later request.
                await self._close_history()
                if isinstance(exc, ConnectionClosed):
                    raise ConnectionError("History connection lost") from None
                raise

    async def close(self):
        self.closed.set()
        try:
            await self._close_history()
        finally:
            await super().close()
