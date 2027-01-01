"""Two owner-isolated synthetic App Servers intentionally return identical thread IDs."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from time import time
from uuid import uuid4

import asyncssh
import httpx
from browser_client import AsyncBrowserClient, login_cookie

from codex_rc.server.config import ServerConfig
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.ownership import SocketInventory, activate_inventory
from codex_rc.server.web import create_app
from test_sessions import metadata, T


class FakeWire:
    def __init__(self, name):
        self.name = name
        self.cwd = metadata(T)["cwd"]
        self.q = asyncio.Queue()
        self.calls = []
        self.responses = []
        self.pause = None
        self.goal = {"threadId": T, "objective": "fixture goal", "status": "active", "updatedAt": 1}
        self.history_item = {"id": "text", "type": "agentMessage", "text": name}
        self.fail_catalog = False
        self.failed_turn = None
        self.used_percent = 10
        self.active_turn = None
        self.fail_write = False
        self.fail_delete = False
        self.account_id = "fixture-account"
        self.account_type = "chatgpt"
        self.has_workspace_routing = True
        self.pause_catalog = None
        self.created = {}
        self.relationships = {}
        self.replays = {}
        self.archived = set()
        self.unloaded = set()
        self.deleted = set()
        self.fail_create = False
        self.directory_info = {"isDirectory": True, "isFile": False, "isSymlink": False}
        self.indexed_created = {}
        self.model = "fixture"
        self.profile = None
        self.queue_items = [{"id": "q1", "input": [{"type": "text", "text": "fixture queued"}]}]

    async def connect(self):
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self.q.get()
        if msg is None:
            raise StopAsyncIteration
        return msg

    async def send(self, raw):
        msg = json.loads(raw)
        if "id" not in msg:
            return
        if "method" not in msg:
            self.responses.append(msg)
            return
        method = msg["method"]
        params = msg.get("params", {})
        self.calls.append((method, params))
        data = {}
        if method == "thread/list" and self.fail_catalog:
            await self.q.put(json.dumps({"id": msg["id"], "error": {"code": -1, "message": "fixture"}}))
            return
        if method == "thread/list":
            if self.pause_catalog:
                await self.pause_catalog.wait()
            assert params["currentAccountOnly"] is True
            ids = params.get("includedThreadIds", [T])
            rows = (
                [dict(metadata(T), name=self.name, cwd=self.cwd)]
                if T in ids and T not in self.deleted
                else []
            )
            rows.extend(
                v
                for k, v in self.indexed_created.items()
                if k in params.get("includedThreadIds", self.indexed_created)
            )
            if params.get("ancestorThreadId"):
                rows = [
                    r
                    for r in self.relationships.values()
                    if r.get("parentThreadId") == params["ancestorThreadId"]
                    and ("includedThreadIds" not in params or r["id"] in ids)
                ]
            elif params.get("attachedToThreadId"):
                rows = [
                    r
                    for r in self.relationships.values()
                    if r.get("attachedToThreadId") == params["attachedToThreadId"]
                ]
            elif "includedThreadIds" in params:
                rows.extend(r for r in self.relationships.values() if r["id"] in ids)
            rows = [r for r in rows if bool(params.get("archived")) == (r["id"] in self.archived)]
            if params.get("cwd"):
                rows = [row for row in rows if row["cwd"] == params["cwd"]]
            data = {
                "data": rows,
                "nextCursor": None
                if params.get("cursor") or params.get("ancestorThreadId")
                else "upstream-cursor",
            }
        elif method == "thread/read":
            ident = params["threadId"]
            if ident in self.relationships:
                meta = self.relationships[ident]
            elif ident in self.created:
                meta = self.created[ident]
            else:
                assert ident == T and T not in self.deleted
                meta = dict(
                    metadata(
                        T,
                        {"type": "active"}
                        if self.active_turn
                        else {"type": "notLoaded"}
                        if T in self.archived
                        else {"type": "idle"},
                    ),
                    name=self.name,
                    model=self.model,
                    cwd=self.cwd,
                )
            if self.failed_turn and not self.active_turn:
                meta = dict(meta, status={"type": "systemError"})
            data = {"thread": meta}
        elif method == "fs/getMetadata":
            assert params == {"path": self.cwd}
            data = self.directory_info
        elif method == "thread/start":
            if self.fail_create:
                await self.q.put(json.dumps({"id": msg["id"], "error": {"code": -1, "message": "fixture"}}))
                return
            assert params == {"cwd": self.cwd}
            ident = str(uuid4())
            self.created[ident] = dict(metadata(ident), name="New fixture", cwd=self.cwd)
            data = {"thread": self.created[ident]}
        elif method == "thread/name/set":
            if params["threadId"] in self.created:
                self.created[params["threadId"]]["name"] = params["name"]
            else:
                assert params["threadId"] == T
                self.name = params["name"]
        elif method == "thread/archive":
            self.archived.add(params["threadId"])
        elif method == "thread/unarchive":
            self.archived.remove(params["threadId"])
        elif method == "thread/delete":
            if self.fail_delete:
                error = (
                    self.fail_delete
                    if isinstance(self.fail_delete, dict)
                    else {"code": -1, "message": "fixture"}
                )
                await self.q.put(json.dumps({"id": msg["id"], "error": error}))
                return
            self.deleted.add(params["threadId"])
        elif method == "thread/resume":
            if params["threadId"] in self.relationships:
                assert params == {"threadId": params["threadId"], "excludeTurns": True}
                data = {"thread": self.relationships[params["threadId"]]}
            else:
                data = {
                    "thread": dict(metadata(T), name=self.name, model=self.model, cwd=self.cwd),
                    "model": self.model,
                    "initialTurnsPage": {"data": []},
                }
        elif method in ("turn/start", "turn/steer", "turn/interrupt"):
            if self.fail_write:
                await self.q.put(json.dumps({"id": msg["id"], "error": {"code": -1, "message": "fixture"}}))
                return
            if method == "turn/start":
                self.active_turn = "fixture-turn"
                data = {"turn": {"id": self.active_turn, "status": "inProgress", "items": []}}
            elif method == "turn/steer":
                assert params["expectedTurnId"] == self.active_turn
                data = {"turnId": self.active_turn}
            else:
                assert params["turnId"] == self.active_turn
                self.active_turn = None
        elif method == "thread/loaded/list":
            data = {
                "data": [
                    ident
                    for ident in [T, *self.created, *self.relationships]
                    if ident not in self.archived and ident not in self.deleted and ident not in self.unloaded
                ]
            }
        elif method == "thread/turns/list":
            assert params["itemsView"] == "notLoaded"
            data = {
                "data": [
                    {
                        "id": "turn",
                        "status": "completed",
                        "startedAt": 1000,
                        "completedAt": 1330,
                        "durationMs": 330000,
                        "items": [],
                    }
                ]
            }
            if self.failed_turn:
                data = {"data": [self.failed_turn]}
        elif method == "thread/items/list":
            if self.pause:
                await self.pause.wait()
            data = {
                "data": [
                    {
                        "turnId": "turn",
                        "startedAtMs": 1000,
                        "item": self.history_item,
                    }
                ]
            }
            if not params.get("turnId") and not params.get("cursor"):
                data["nextCursor"] = "search-fixture-cursor"
        elif method == "thread/items/read":
            data = {"data": [{"turnId": "turn", "item": self.history_item}]}
        elif method == "model/list":
            data = {
                "data": [
                    {
                        "id": "fixture",
                        "model": "fixture",
                        "displayName": "Fixture",
                        "isDefault": True,
                        "inputModalities": ["text", "image"],
                        "defaultReasoningEffort": "medium",
                        "supportedReasoningEfforts": [
                            {"reasoningEffort": "medium", "description": "Fixture"}
                        ],
                        "serviceTiers": [{"id": "priority", "name": "Fast", "description": "Fixture"}],
                    }
                ]
            }
        elif method == "permissionProfile/list":
            assert params["cwd"] == "/workspace/test"
            data = {
                "data": [{"id": "fixture-safe", "allowed": True}, {"id": "fixture-denied", "allowed": False}]
            }
        elif method == "thread/settings/update":
            if "permissions" in params:
                self.profile = params["permissions"]
                settings = {"activePermissionProfile": {"id": self.profile}}
            else:
                self.model = params.get("model", self.model)
                settings = {k: params[k] for k in ("model", "effort", "serviceTier") if k in params}
            await self.q.put(
                json.dumps(
                    {
                        "method": "thread/settings/updated",
                        "params": {"threadId": T, "threadSettings": settings},
                    }
                )
            )
        elif method == "thread/queue/list":
            data = {"data": self.queue_items}
        elif method.startswith("thread/queue/"):
            action = method.split("/")[-1]
            if action == "add":
                self.queue_items.append({"id": "q2", "input": params["input"]})
            elif action == "update":
                item = next(i for i in self.queue_items if i["id"] == params["queuedSubmissionId"])
                item["input"] = params["input"]
            elif action == "reorder":
                self.queue_items = [
                    next(i for i in self.queue_items if i["id"] == ident)
                    for ident in params["queuedSubmissionIds"]
                ]
            elif action in {"delete", "start"}:
                self.queue_items = [i for i in self.queue_items if i["id"] != params["queuedSubmissionId"]]
            await self.q.put(json.dumps({"method": "thread/queue/changed", "params": {"threadId": T}}))
        elif method == "thread/goal/get":
            data = {"goal": self.goal}
        elif method == "thread/goal/set":
            updated = (self.goal or {}).get("updatedAt", 0) + 1
            self.goal = {**(self.goal or {}), **params, "updatedAt": updated}
            data = {"goal": self.goal}
        elif method == "thread/goal/clear":
            self.goal = None
            data = {"cleared": True}
        elif method == "account/read":
            data = {"account": {"type": self.account_type} if self.account_type else None}
            if self.account_type == "chatgpt":
                data.update(
                    userId="synthetic-native-user",
                    workspaceRouting={"chatgptAccountId": self.account_id}
                    if self.has_workspace_routing
                    else None,
                )
            else:
                data["requiresOpenaiAuth"] = self.account_type == "apiKey"
        elif method == "accountSession/list":
            assert params == {"refreshWorkspaceMetadata": False}
            data = {
                "activeSessionId": "fixture-managed-session",
                "sessions": [
                    {
                        "sessionId": "fixture-managed-session",
                        "isActive": True,
                        "userId": "synthetic-native-user",
                        "selectedWorkspaceAccountId": self.account_id,
                    }
                ],
            }
        elif method == "account/usage/read":
            data = {
                "summary": {"tokens": 12},
                "dailyUsageBuckets": [{"startDate": "2000-01-01", "tokens": 12}],
            }
        elif method == "account/rateLimits/read":
            data = {"rateLimits": {"limitId": "default", "primary": {"usedPercent": self.used_percent}}}
        elif method != "initialize":
            raise AssertionError(method)
        await self.q.put(json.dumps({"id": msg["id"], "result": data}))
        if method == "thread/resume":
            for request in self.replays.get(params["threadId"], ()):
                await self.q.put(json.dumps(request))

    async def close(self):
        await self.q.put(None)


class CatalogFixture(unittest.IsolatedAsyncioTestCase):
    wire_type = FakeWire

    def use_history_channel(self, transmit):
        # A runtime-checkable protocol can cache a class match after a patch
        # ends. Keep the optional history capability local to this fixture.
        readers = []

        class HistoryWire(FakeWire):
            async def send(self, raw):
                return await transmit(self, raw)

            def history_transport(self):
                reader = type(self)("readonly")
                reader.account_id, reader.account_type = self.account_id, self.account_type
                readers.append(reader)
                return reader

        self.wire_type = HistoryWire
        return readers

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        origin = "https://localhost:6202"
        await self.setup_catalog(
            ServerConfig(
                root / "central.db",
                b"d" * 32,
                frozenset({origin}),
                root,
                root,
                root,
            ),
            origin,
        )

    async def reconnect_account(self, target, account_id):
        """Explicit login on a new synthetic transport after a native account switch."""
        await self.runtime.stop(target)
        body = dict(method="password", password="fixture", operationId=str(uuid4()))
        response = await self.a.post(f"/api/v2/targets/{target}/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        entry = self.runtime.active[target]
        entry.rpc.transport.account_id = account_id
        await asyncio.wait_for(entry.verification_done.wait(), 3)
        self.assertTrue(entry.online)
        return entry

    async def setup_catalog(self, config, origin, owner_hash="hash"):
        self.origin = origin
        app = self.app = create_app(config)
        self.runtime = app.state.connections
        repo = app.state.repository
        self.owner = repo.bootstrap_admin("fixture-one", owner_hash)
        other = repo.create_user("fixture-two", "hash")
        self.wires = {}

        def transport(binding, credential, *, authorize_start=None):
            wire = self.wires[binding.username] = self.wire_type(binding.username)
            return wire

        self.runtime.transport_factory = transport
        self.addAsyncCleanup(self.runtime.close)

        def client(user):
            token = "fixture-" + user["id"]
            repo.issue(
                user["id"],
                owner_hash if user == self.owner else "hash",
                app.state.auth.digest(token),
                time() + 600,
            )
            web = AsyncBrowserClient(
                base_url=self.origin,
                transport=httpx.ASGITransport(app=app),
                headers={"origin": self.origin},
                cookies={login_cookie(app): token},
            )
            self.addAsyncCleanup(web.aclose)
            return web, app.state.auth.identity(token)

        self.a, identity = client(self.owner)
        self.identity = identity
        self.b, _ = client(other)
        key = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode()
        activate_inventory(
            repo,
            SocketInventory(
                {
                    "hosts": [{"id": "node", "endpoints": ["192.0.2.10"]}],
                    "sockets": [
                        {
                            "id": name,
                            "host": "node",
                            "linux_user": name,
                            "paths": [f"/fixture/{name}.sock"],
                            "user_id": identity.user_id,
                            "workspace_id": identity.workspace_id,
                        }
                        for name in ("alpha", "beta")
                    ],
                },
                {("192.0.2.10", 22): key},
            ),
        )
        self.ids = []
        for name in ("alpha", "beta"):
            binding = ApprovedSSHBinding(
                "192.0.2.10",
                22,
                name,
                "/fixture/" + name + ".sock",
                key,
            )
            registry = self.runtime.registry
            approval = registry.approve(identity.user_id, name, binding)
            target = registry.claim(identity, approval)
            self.ids.append(target)
            response = await self.a.post(
                f"/api/v2/targets/{target}/connect",
                json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
            )
            self.assertEqual(response.status_code, 202)
        async with asyncio.timeout(3):
            while not all(self.runtime.active[t].online for t in self.ids):
                await asyncio.sleep(0.01)
