from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from uuid import uuid4

from . import __version__

from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed

from .transport import AppServerTransport

log = logging.getLogger(__name__)


def is_workspace_routing_ready(message: dict) -> bool:
    """Codex 0.180 can finish same-owner routing discovery after initialize."""
    params = message.get("params")
    return (
        message.get("method") == "account/updated"
        and "id" not in message
        and isinstance(params, dict)
        and params.get("reason") == "workspaceRoutingReady"
        and params.get("authMode") in ("chatgpt", "chatgptAuthTokens")
    )


class RpcError(Exception):
    def __init__(self, code: int, message: str, *, reason: str | None = None):
        super().__init__(message)
        self.code = code
        self.reason = reason

    @classmethod
    def from_wire(cls, error: dict) -> RpcError:
        """Keep only allowlisted protocol conditions, never raw upstream text."""
        code = error.get("code", -1)
        code = code if type(code) is int else -1
        message = error.get("message")
        reason = None
        if code == -32601 and message == "thread/items/list is not supported yet":
            reason = "items_list_unavailable"
        elif (
            code == -32600
            and isinstance(error.get("data"), dict)
            and error["data"].get("config_write_error_code") == "configVersionConflict"
        ):
            reason = "config_version_conflict"
        elif (
            code == -32600
            and isinstance(message, str)
            and re.fullmatch(
                r"thread [0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12} is not materialized yet; "
                r"thread/turns/list is unavailable before first user message",
                message,
            )
        ):
            reason = "history_not_materialized"
        elif code == -32600 and isinstance(message, str):
            # Native thread removal preconditions (Codex 0.173/0.174). Match
            # only exact documented/source-verified refusal shapes; arbitrary
            # -32600 errors may occur after partial deletion and stay unknown.
            ident = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
            if re.fullmatch(rf"thread {ident} already has an active writer", message):
                reason = "thread_writer_active"
            elif message == "live internal threads can only be removed by their owner":
                reason = "thread_worker_owned"
            elif message == "goals feature is disabled":
                reason = "goals_disabled"
            elif re.fullmatch(
                rf"cannot delete thread while attached thread {ident} exists; delete the attached thread first",
                message,
            ):
                reason = "thread_attached_dependency"
            elif re.fullmatch(rf"cannot delete thread {ident}: forked history still references it", message):
                reason = "thread_fork_dependency"
            elif re.fullmatch(rf"thread is not persisted and cannot be deleted: {ident}", message):
                reason = "thread_not_persisted"
        return cls(code, "RPC error", reason=reason)


class AppServer:
    """One bidirectional connection; RPC responses and server requests are distinct."""

    history_only = False

    def __init__(self, transport: AppServerTransport, event: Callable[[dict, int], None]):
        self.transport = transport
        self.event = event
        self.ws: ClientConnection | None = None
        self.reader: asyncio.Task | None = None
        self.waiters: dict[str, asyncio.Future] = {}
        self.closed = asyncio.Event()
        self.sequence = 0
        self.send_lock = asyncio.Lock()
        self.codex_home: str | None = None
        self.server_version: tuple[int, int, int] | None = None
        self._dispatch_checks: dict[asyncio.Task, Callable[[], Awaitable[None]]] = {}

    @contextmanager
    def check_dispatch(self, check: Callable[[], Awaitable[None]]):
        """Guard explicit sends by this task on this connection, including cancellation."""
        task = asyncio.current_task()
        if task is None or task in self._dispatch_checks:
            raise RuntimeError("Invalid dispatch scope")
        self._dispatch_checks[task] = check
        try:
            yield
        finally:
            del self._dispatch_checks[task]

    async def connect(self) -> None:
        self.codex_home = None
        self.server_version = None
        self.ws = await self.transport.connect()
        self.closed.clear()
        self.reader = asyncio.create_task(self._read())
        try:
            initialized = await self.call(
                "initialize",
                {
                    "clientInfo": {"name": "codex-rc", "title": "Codex RC", "version": __version__},
                    "capabilities": {
                        "experimentalApi": True,
                        **({"requiredHumanApproval": True} if not self.history_only else {}),
                    },
                },
            )
            await self.send({"method": "initialized"})
            if isinstance(initialized, dict) and isinstance(initialized.get("codexHome"), str):
                self.codex_home = initialized["codexHome"]
            # Config writers need a recognized native build as well as a
            # compatible protocol. Do not retain host details from userAgent.
            agent = initialized.get("userAgent") if isinstance(initialized, dict) else None
            if isinstance(agent, str) and (
                version := re.match(r"[^\s/]+/([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})(?:\s|$)", agent)
            ):
                self.server_version = (int(version[1]), int(version[2]), int(version[3]))
        except BaseException:
            await self.close()
            raise

    def _receive(self, raw: str | bytes) -> None:
        # Keep parsed frames, futures and upstream errors out of the idle
        # reader's locals. A config/read can contain unrelated private data.
        try:
            msg = json.loads(raw)
            if not isinstance(msg, dict):
                raise ValueError("Invalid message envelope")
            if "id" in msg and not isinstance(msg["id"], (str, int)):
                raise ValueError("Invalid request id")
            if "method" in msg and (
                not isinstance(msg["method"], str)
                or (msg.get("params") is not None and not isinstance(msg["params"], dict))
            ):
                raise ValueError("Invalid notification envelope")
        except (ValueError, TypeError):
            log.warning("Ignored malformed App Server envelope")
            return
        self.sequence += 1
        if "method" not in msg and "id" in msg:
            f = self.waiters.get(msg["id"])
            if f is not None and not f.done():
                if "error" in msg:
                    e = msg["error"] if isinstance(msg["error"], dict) else {}
                    f.set_exception(RpcError.from_wire(e))
                else:
                    if not isinstance(msg.get("result"), dict):
                        f.set_exception(ConnectionError("Invalid RPC result"))
                    else:
                        f.set_result((msg["result"], self.sequence))
        elif "method" in msg:
            try:
                self.event(msg, self.sequence)
            except (ValueError, KeyError, TypeError, AttributeError):
                log.warning("Ignored malformed App Server event")

    async def _read(self) -> None:
        oversized = False
        try:
            assert self.ws is not None
            async for raw in self.ws:
                self._receive(raw)
                del raw
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            oversized = isinstance(exc, ConnectionClosed) and any(
                frame and frame.code == 1009 for frame in (exc.sent, exc.rcvd)
            )
            if not self.history_only or not oversized:
                log.warning("App Server connection ended (%s)", type(exc).__name__)
        finally:
            self.closed.set()
            for f in self.waiters.values():
                if not f.done():
                    if oversized and self.history_only:
                        f.set_exception(
                            RpcError(-1, "History response too large", reason="history_too_large")
                        )
                    else:
                        f.set_exception(ConnectionResetError("App Server disconnected"))

    async def send(self, msg: dict, *, before_send: Callable[[], None] | None = None) -> None:
        if self.ws is None or self.closed.is_set():
            raise ConnectionResetError("App Server disconnected")
        # The async preflight can issue an ordinary read over this connection.
        # Keep it outside the send lock and keep the final synchronous claim inside.
        if before_send:
            check = self._dispatch_checks.get(asyncio.current_task())
            if check:
                await check()
        async with self.send_lock:
            if self.ws is None or self.closed.is_set():
                raise ConnectionResetError("App Server disconnected")
            if before_send:
                before_send()
            await self.ws.send(json.dumps(msg, ensure_ascii=False, separators=(",", ":")))

    async def request(
        self, method: str, params: dict, timeout: float = 20, *, before_send: Callable[[], None] | None = None
    ) -> tuple[dict, int]:
        request_id = f"rc-{uuid4()}"
        f = asyncio.get_running_loop().create_future()
        self.waiters[request_id] = f
        try:
            await self.send({"id": request_id, "method": method, "params": params}, before_send=before_send)
            return await asyncio.wait_for(f, timeout)
        finally:
            self.waiters.pop(request_id, None)
            # A connection may close while send() is still awaiting its lock.
            # Consume the orphaned response exception without changing the
            # transport failure returned to the caller.
            if not f.done():
                f.cancel()
            elif not f.cancelled():
                f.exception()
            if not f.done():
                f.cancel()

    async def call(
        self, method: str, params: dict, timeout: float = 20, *, before_send: Callable[[], None] | None = None
    ) -> dict:
        result, _ = await self.request(method, params, timeout, before_send=before_send)
        return result

    async def respond(
        self, request_id: str | int, result: dict, *, before_send: Callable[[], None] | None = None
    ) -> None:
        await self.send({"id": request_id, "result": result}, before_send=before_send)

    async def close(self) -> None:
        # Stop dispatch and receive before the SSH proxy can drop the stream.
        # The transport still owns the WebSocket close handshake and SSH cleanup.
        self.closed.set()
        if self.reader is not None:
            self.reader.cancel()
        try:
            await self.transport.close()
        finally:
            if self.reader is not None:
                await asyncio.gather(self.reader, return_exceptions=True)
            self.reader = None
            self.ws = None
