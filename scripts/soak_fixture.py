"""Read-only Codex wire and disposable authorized Central environments for load measurements."""

import asyncio
import json
import time
from uuid import UUID, uuid4

import asyncssh
import httpx

from codex_rc.central.ownership import SocketInventory, activate_inventory
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.tab_sessions import COOKIE_PREFIX, TAB_PREFIX

SLOT = "e" * 32
COOKIE = COOKIE_PREFIX + SLOT
TAB = TAB_PREFIX + SLOT


class SyntheticWire:
    """Read-only protocol simulator; any unexpected mutation fails the harness."""

    def __init__(self, name, count, catalog_delay=0):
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
        self.queue = asyncio.Queue()
        self.closed = False
        self.received = 0

    async def connect(self):
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self.queue.get()
        if msg is None:
            raise StopAsyncIteration
        self.received += 1
        return msg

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

    async def close(self):
        if not self.closed:
            self.closed = True
            await self.queue.put(None)

    async def send(self, raw):
        msg = json.loads(raw)
        if "id" not in msg:
            if msg.get("method") != "initialized":
                raise AssertionError("Unexpected synthetic notification")
            return
        method = msg.get("method")
        params = msg.get("params") or {}
        result = {}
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
            page = params.get("initialTurnsPage", {})
            if (
                set(params) != {"threadId", "initialTurnsPage", "excludeTurns"}
                or params["threadId"] not in self.index
                or params["excludeTurns"] is not True
                or set(page) != {"limit", "itemsView", "sortDirection"}
                or page["itemsView"] != "full"
                or page["sortDirection"] != "desc"
            ):
                raise AssertionError("Unsafe synthetic subscription")
            result = {
                "thread": self.index[params["threadId"]],
                "initialTurnsPage": {"data": [], "nextCursor": None},
            }
        elif method == "thread/turns/list":
            assert params["itemsView"] == "notLoaded"
            result = {
                "data": [
                    {
                        "id": "synthetic-turn",
                        "status": "completed",
                        "startedAt": 1,
                        "completedAt": 2,
                        "durationMs": 1000,
                        "items": [],
                    }
                ]
            }
        elif method == "thread/items/list":
            ident = params["threadId"]
            assert ident in self.index
            result = {
                "data": [
                    {
                        "turnId": "synthetic-turn",
                        "startedAtMs": 1000,
                        "item": {"id": "synthetic-message", "type": "agentMessage", "text": self.name},
                    }
                ],
                "nextCursor": None,
            }
        elif method == "account/read":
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
        elif method != "initialize":
            raise AssertionError(f"Unsupported synthetic method: {method}")
        await asyncio.sleep(0.001)
        await self.queue.put(json.dumps({"id": msg["id"], "result": result}))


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


async def central_targets(app, origin, users, threads, seconds, slow_ms=0, observe=None, dispatch=None):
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
                f"{TAB}/targets/{target}/connect",
                json={"method": "password", "password": "synthetic", "operationId": str(uuid4())},
            )
            assert reply.status_code == 202, reply.status_code
    async with asyncio.timeout(15):
        while len(runtime.active) != len(target_names) or not all(e.online for e in runtime.active.values()):
            await asyncio.sleep(0.03)

    return owners, clients, target_names, factory.wires
