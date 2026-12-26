"""Read-only Codex wire and disposable authorized Codex RC environments for load measurements."""

import asyncio
import json
import time
from uuid import UUID, uuid4

import asyncssh
import httpx

from codex_rc.server.ownership import SocketInventory, activate_inventory
from codex_rc.server.ssh_connector import ApprovedSSHBinding

COOKIE = "__Host-rc-login-6202"
API = "/api/v2"


class _Channel:
    """Each simulated WebSocket owns its response queue and receive sequence."""

    def __init__(self):
        self.queue = asyncio.Queue()
        self.closed = False
        self.received = 0

    async def connect(self):
        if self.closed:
            raise ConnectionError("Synthetic link is closed")
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self.queue.get()
        if msg is None:
            raise StopAsyncIteration
        self.received += 1
        return msg

    async def close(self):
        if not self.closed:
            self.closed = True
            await self.queue.put(None)

    async def send(self, raw):
        if self.closed:
            raise ConnectionError("Synthetic link is closed")
        msg = json.loads(raw)
        if "id" not in msg:
            if msg.get("method") != "initialized":
                raise AssertionError("Unexpected synthetic notification")
            return
        method = msg.get("method")
        params = msg.get("params") or {}
        result = await self.request(method, params)
        await asyncio.sleep(0.001)
        await self.queue.put(json.dumps({"id": msg["id"], "result": result}))


class _HistoryChannel(_Channel):
    """A second channel cannot enumerate threads, attach or issue commands."""

    def __init__(self, parent):
        super().__init__()
        self.parent = parent

    async def close(self):
        if self.parent.history is self:
            self.parent.history = None
        await super().close()

    async def request(self, method, params):
        if method == "initialize":
            if params.get("capabilities") != {"experimentalApi": True}:
                raise AssertionError("History channel must not claim human approval")
            return {}
        if method in {"account/read", "accountSession/list"}:
            return await self.parent.request(method, params)
        if method not in {"thread/items/list", "thread/items/read"}:
            raise AssertionError(f"Unsupported synthetic history method: {method}")
        if params.get("threadId") not in self.parent.index:
            raise AssertionError("Unknown synthetic thread")
        turn = params.get("turnId")
        if turn is not None and not any(row["id"] == turn for row in self.parent.turns):
            raise AssertionError("Unknown synthetic turn")
        if method == "thread/items/list":
            keys = {"threadId", "turnId", "cursor", "limit", "sortDirection", "deferImages", "deferOutput"}
            cursor = params.get("cursor")
            limit = params.get("limit")
            defer = params.get("deferOutput")
            if (
                params.keys() - keys
                or params.get("sortDirection") != "desc"
                or params.get("deferImages") is not True
                or type(limit) is not int
                or not 1 <= limit <= 16
                or (cursor is not None and (not isinstance(cursor, str) or not cursor))
                or ("turnId" in params and not turn)
                or (
                    "deferOutput" in params
                    and (
                        not turn
                        or not isinstance(defer, dict)
                        or defer.keys() != {"commandExecution", "mcpToolCall"}
                        or any(value is not True for value in defer.values())
                    )
                )
            ):
                raise AssertionError("Invalid synthetic item page")
        elif (
            params.keys() - {"threadId", "turnId", "itemIds", "deferImages"}
            or not turn
            or params.get("itemIds") != ["synthetic-message"]
            or type(params.get("deferImages", False)) is not bool
        ):
            raise AssertionError("Invalid synthetic item read")
        item = {
            "turnId": "synthetic-turn",
            "startedAtMs": 1000,
            "item": {"id": "synthetic-message", "type": "agentMessage", "text": self.parent.name},
        }
        data = [item] if turn in (None, item["turnId"]) else []
        return {"data": data, **({"nextCursor": None} if method == "thread/items/list" else {})}


class SyntheticWire(_Channel):
    """Read-only protocol simulator; any unexpected mutation fails the harness."""

    def __init__(self, name, count, catalog_delay=0):
        super().__init__()
        self.catalog_delay = catalog_delay
        self.name = name
        self.rows = [
            {
                "id": str(UUID(int=i + 1)),
                "name": f"{name} / fixture {i:04}",
                "cwd": f"/fixture/project-{i % 5}",
                "source": "cli",
                "status": {"type": "idle"},
                "updatedAt": i + 1,
                "canAcceptDirectInput": True,
            }
            for i in range(count)
        ]
        self.index = {row["id"]: row for row in self.rows}
        self.turns = [
            {
                "id": "synthetic-turn",
                "status": "completed",
                "startedAt": 1,
                "completedAt": 2,
                "durationMs": 1000,
                "itemsView": "notLoaded",
                "items": [],
            }
        ]
        self.history = None

    def history_transport(self):
        if self.closed:
            raise ConnectionError("Synthetic link is closed")
        if self.history is not None:
            raise AssertionError("Only one synthetic history channel is allowed")
        self.history = _HistoryChannel(self)
        return self.history

    async def close(self):
        await super().close()
        if self.history is not None:
            await self.history.close()

    def notify_usage(self):
        """Enqueue a native event, returning its ordered wire position including pending replies."""
        if self.closed:
            raise ConnectionError("Synthetic link is closed")
        self.queue.put_nowait(
            json.dumps(
                {
                    "method": "account/rateLimits/updated",
                    "params": {"rateLimits": {"limitId": "synthetic", "primary": {"usedPercent": 12}}},
                }
            )
        )
        return self.received + self.queue.qsize()

    def turn_page(self, page, *, initial=False):
        cursor = page.get("cursor")
        limit = page.get("limit")
        if (
            page.keys() - {"limit", "itemsView", "sortDirection", "cursor"}
            or page.get("itemsView") != "notLoaded"
            or page.get("sortDirection") != "desc"
            or type(limit) is not int
            or (initial and ("cursor" in page or limit != 1))
            or (not initial and limit not in {1, 2, 100})
            or (cursor is not None and (not isinstance(cursor, str) or not cursor.isdecimal()))
        ):
            raise AssertionError("Invalid synthetic turn metadata page")
        start = int(cursor or 0)
        end = start + limit
        return {"data": self.turns[start:end], "nextCursor": str(end) if end < len(self.turns) else None}

    async def request(self, method, params):
        if method == "initialize":
            return {}
        if method == "thread/list":
            if self.catalog_delay:
                await asyncio.sleep(self.catalog_delay)
            assert params["currentAccountOnly"] is True
            rows = self.rows
            if params.get("includedThreadIds"):
                rows = [self.index[i] for i in params["includedThreadIds"] if i in self.index]
            if params.get("archived"):
                rows = []
            start = int(params.get("cursor") or 0)
            end = start + params.get("limit", 100)
            result = {"data": rows[start:end], "nextCursor": str(end) if end < len(rows) else None}
        elif method == "thread/loaded/list":
            start = int(params.get("cursor") or 0)
            end = start + params["limit"]
            result = {
                "data": list(self.index)[start:end],
                "nextCursor": str(end) if end < len(self.index) else None,
            }
        elif method == "thread/read":
            result = {"thread": self.index[params["threadId"]]}
        elif method == "thread/resume":
            # A device-bound WSS subscribes to already-loaded threads. Never
            # accept a history restore, a settings override, or a new turn.
            if (
                set(params) != {"threadId", "initialTurnsPage", "excludeTurns"}
                or params["threadId"] not in self.index
                or params["excludeTurns"] is not True
                or not isinstance(params["initialTurnsPage"], dict)
            ):
                raise AssertionError("Unsafe synthetic subscription")
            result = {
                "thread": self.index[params["threadId"]],
                "initialTurnsPage": self.turn_page(params["initialTurnsPage"], initial=True),
            }
        elif method == "thread/turns/list":
            if params.get("threadId") not in self.index:
                raise AssertionError("Unknown synthetic thread")
            result = self.turn_page({k: v for k, v in params.items() if k != "threadId"})
        elif method == "account/read":
            if params.keys() != {"refreshToken"} or params["refreshToken"] is not False:
                raise AssertionError("Unexpected synthetic account refresh")
            result = {"account": {"type": "chatgpt"}, "userId": self.name}
        elif method == "accountSession/list":
            assert params == {"refreshWorkspaceMetadata": False}
            result = {
                "activeSessionId": "synthetic-session",
                "sessions": [
                    {
                        "sessionId": "synthetic-session",
                        "isActive": True,
                        "userId": self.name,
                        "selectedWorkspaceAccountId": self.name + "-workspace",
                    }
                ],
            }
        elif method == "account/rateLimits/read":
            result = {"rateLimits": {"limitId": "synthetic", "primary": {"usedPercent": 12}}}
        else:
            raise AssertionError(f"Unsupported synthetic method: {method}")
        return result


class SyntheticTransports:
    """Mirror the SSH factory signature, with no credentials or start capability retained."""

    def __init__(self, threads, slow_ms):
        self.threads = threads
        self.slow_ms = slow_ms
        self.wires = {}

    def __call__(self, binding, credential, *, authorize_start=None):
        name = binding.username
        delay = self.slow_ms / 1000 if name == "synthetic-target-0-1" else 0
        wire = SyntheticWire(name, self.threads, delay)
        self.wires[name] = wire
        return wire


async def synthetic_targets(app, origin, users, threads, seconds, slow_ms=0, observe=None, dispatch=None):
    repo = app.state.repository
    auth = app.state.auth
    runtime = app.state.connections
    factory = SyntheticTransports(threads, slow_ms)
    runtime.transport_factory = factory
    clients = []
    owners = []
    target_names = {}
    hostkey = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
    for i in range(users):
        name = f"synthetic-user-{i}"
        user = (
            repo.bootstrap_admin(name, "synthetic-hash")
            if i == 0
            else repo.create_user(name, "synthetic-hash")
        )
        devices = []
        for _ in range(2):
            token = str(uuid4())
            repo.issue(user["id"], "synthetic-hash", auth.digest(token), time.time() + seconds + 3600)
            identity = auth.identity(token)
            web = httpx.AsyncClient(
                base_url=origin,
                headers={"origin": origin, "x-rc-device": identity.device_id},
                cookies={COOKIE: token},
                transport=httpx.ASGITransport(app=dispatch or app),
                event_hooks={"response": [observe]} if observe else {},
            )
            devices.append((web, token, identity))
            clients.append(web)
        owners.append((devices, []))

    sockets = []
    for i, (devices, ids) in enumerate(owners):
        owner = devices[0][2]
        for j in range(2):
            name = f"synthetic-target-{i}-{j}"
            sockets.append(
                {
                    "id": name,
                    "host": "fixture",
                    "linux_user": name,
                    "paths": [f"/fixture/{name}.sock"],
                    "user_id": owner.user_id,
                    "workspace_id": owner.workspace_id,
                }
            )
    activate_inventory(
        repo,
        SocketInventory(
            {"hosts": [{"id": "fixture", "endpoints": ["192.0.2.10"]}], "sockets": sockets},
            {("192.0.2.10", 22): hostkey},
        ),
    )
    for i, (devices, ids) in enumerate(owners):
        owner = devices[0][2]
        for j in range(2):
            target_name = f"synthetic-target-{i}-{j}"
            binding = ApprovedSSHBinding(
                "192.0.2.10", 22, target_name, f"/fixture/{target_name}.sock", hostkey
            )
            approved = runtime.registry.approve(owner.user_id, target_name, binding)
            target = runtime.registry.claim(owner, approved)
            ids.append(target)
            target_names[target] = target_name
            reply = await devices[0][0].post(
                f"{API}/targets/{target}/connect",
                json={"method": "password", "password": "synthetic", "operationId": str(uuid4())},
            )
            assert reply.status_code == 202, reply.status_code
    async with asyncio.timeout(15):
        while len(runtime.active) != len(target_names) or not all(e.online for e in runtime.active.values()):
            await asyncio.sleep(0.03)

    return owners, clients, target_names, factory.wires
