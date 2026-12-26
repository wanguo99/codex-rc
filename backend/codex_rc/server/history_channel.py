"""Isolate unbounded native item and config reads from the live SSH subscription."""

from __future__ import annotations

import asyncio

from websockets.exceptions import ConnectionClosed

from ..plan_tool import CONFIG_READ_PARAMS
from ..rpc import AppServer, RpcError, is_workspace_routing_ready
from ..session_scan import valid_id
from ..transport import HistoryChannelRetiring
from ..usage import Usage

ITEM_READS = frozenset({"thread/items/list", "thread/items/read"})
HISTORY_METHODS = ITEM_READS | {"initialize", "initialized", "account/read", "accountSession/list"}


def _plan_tool_read(params):
    # No cwd or other overrides. A Python integer must not pass for a JSON boolean.
    return (
        isinstance(params, dict)
        and params.keys() == CONFIG_READ_PARAMS.keys()
        and all(params[key] is value for key, value in CONFIG_READ_PARAMS.items())
    )


def _queue_probe(params):
    # A single queued input can include an image. Keep the response off the
    # live subscription and permit only an existence check, never pagination.
    return (
        isinstance(params, dict)
        and params.keys() == {"threadId", "limit"}
        and valid_id(params["threadId"])
        and type(params["limit"]) is int
        and params["limit"] == 1
    )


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
        method = msg.get("method")
        if method not in HISTORY_METHODS and not (
            (method == "config/read" and _plan_tool_read(msg.get("params")))
            or (method == "thread/queue/list" and _queue_probe(msg.get("params")))
        ):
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
            await self._verify_identity(client)
        return client

    async def _verify_identity(self, client):
        primary = await Usage.read_identity(self, fresh=True, allow_accountless=True)
        secondary = await Usage.read_identity(client, fresh=True, allow_accountless=True)
        if primary is None or primary != secondary or client.account_changed:
            raise HistoryIdentityUnavailable

    async def call(self, method, params, timeout=20, *, before_send=None):
        config = method == "config/read"
        queue = method == "thread/queue/list"
        if config and not _plan_tool_read(params):
            raise PermissionError("Invalid configuration read")
        if queue and not _queue_probe(params):
            raise PermissionError("Invalid queue probe")
        if not config and not queue and method not in ITEM_READS:
            return await super().call(method, params, timeout, before_send=before_send)

        async with asyncio.timeout(timeout), self._history_lock:
            client = None
            try:
                previous = self._history
                client = await self._open_history()
                if config or queue:
                    if (
                        not self.codex_home
                        or client.codex_home != self.codex_home
                        or client.server_version != self.server_version
                    ):
                        raise HistoryIdentityUnavailable
                    if client is previous:
                        await self._verify_identity(client)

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
