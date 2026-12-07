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
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from codex_rc.central.config import CentralConfig
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.ownership import SocketInventory, activate_inventory
from codex_rc.central.web import COOKIE, create_central_app
from test_sessions import metadata, T


class FakeWire:
    def __init__(self, name):
        self.name = name
        self.cwd = metadata(T)["cwd"]
        self.q = asyncio.Queue()
        self.calls = []
        self.responses = []
        self.pause = None
        self.fail_catalog = False
        self.active_turn = None
        self.fail_write = False
        self.fail_delete = False
        self.account_id = "fixture-account"
        self.has_workspace_routing = True
        self.pause_catalog = None
        self.created = {}
        self.relationships = {}
        self.archived = set()
        self.unloaded = set()
        self.deleted = set()
        self.fail_create = False
        self.directory_info = {"isDirectory": True, "isFile": False, "isSymlink": False}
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
            if params.get("ancestorThreadId"):
                rows = [
                    r
                    for r in self.relationships.values()
                    if r.get("parentThreadId") == params["ancestorThreadId"]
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
        elif method == "thread/items/list":
            if self.pause:
                await self.pause.wait()
            data = {
                "data": [
                    {
                        "turnId": "turn",
                        "startedAtMs": 1000,
                        "item": {"id": "text", "type": "agentMessage", "text": self.name},
                    }
                ]
            }
            if params.get("limit") == 20 and not params.get("cursor"):
                data["nextCursor"] = "search-fixture-cursor"
        elif method == "thread/items/read":
            data = {
                "data": [
                    {"turnId": "turn", "item": {"id": "text", "type": "agentMessage", "text": self.name}}
                ]
            }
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
            data = {"goal": {"threadId": T, "objective": "fixture goal", "status": "active"}}
        elif method == "account/read":
            data = {
                "account": {"type": "chatgpt"},
                "userId": "synthetic-native-user",
                "workspaceRouting": {"chatgptAccountId": self.account_id}
                if self.has_workspace_routing
                else None,
            }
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
            data = {"rateLimits": {"limitId": "default", "primary": {"usedPercent": 10}}}
        elif method != "initialize":
            raise AssertionError(method)
        await self.q.put(json.dumps({"id": msg["id"], "result": data}))

    async def close(self):
        await self.q.put(None)


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.origin = "https://localhost:6201"
        app = self.app = create_central_app(
            CentralConfig(
                root / "central.db",
                b"d" * 32,
                frozenset({self.origin}),
                root,
                root,
                root,
                push_contact="mailto:fixture@example.invalid",
            )
        )
        self.runtime = app.state.connections
        repo = app.state.repository
        self.owner = repo.bootstrap_admin("fixture-one", "hash")
        other = repo.create_user("fixture-two", "hash")
        self.wires = {}

        def transport(binding, _credential):
            wire = self.wires[binding.username] = FakeWire(binding.username)
            return wire

        self.runtime.transport_factory = transport
        self.addAsyncCleanup(self.runtime.close)

        def client(user):
            token = "fixture-" + user["id"]
            repo.issue(user["id"], "hash", app.state.auth.digest(token), time() + 600)
            web = httpx.AsyncClient(
                base_url=self.origin,
                transport=httpx.ASGITransport(app=app),
                headers={"origin": self.origin},
                cookies={COOKIE: token},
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

    async def test_diagnostics_are_owned_and_release_read_budget(self):
        owner = await self.a.get("/api/v2/diagnostics")
        self.assertEqual(owner.status_code, 200)
        data = owner.json()
        self.assertEqual({t["targetId"] for t in data["targets"]}, set(self.ids))
        self.assertEqual(data["activeConnections"], 2)
        self.assertEqual(data["inFlightReads"], 0)
        self.assertEqual((await self.b.get("/api/v2/diagnostics")).json()["targets"], [])
        self.assertEqual(
            (await self.a.get("/api/v2/diagnostics", headers={"X-RC-Device": "foreign"})).status_code, 401
        )
        self.assertNotIn("hostname", owner.text)
        self.assertNotIn("socketPath", owner.text)

    async def test_concurrent_devices_share_only_the_inflight_catalog_and_cancel_independently(self):
        target = self.ids[0]
        path = f"/api/v2/targets/{target}/threads"
        token = "second-fixture-device"
        self.app.state.repository.issue(
            self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600
        )
        wire = self.wires["alpha"]
        wire.calls.clear()
        wire.pause_catalog = asyncio.Event()
        async with httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as other_device:
            first = asyncio.create_task(self.a.get(path))
            second = asyncio.create_task(other_device.get(path))
            try:
                async with asyncio.timeout(2):
                    while self.app.state.read_budget.targets.get(target) != 2 or not wire.calls:
                        await asyncio.sleep(0)
                self.assertEqual((await self.b.get(path)).status_code, 404)
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                self.assertEqual(self.app.state.read_budget.targets[target], 1)
            finally:
                wire.pause_catalog.set()
                await asyncio.gather(first, second, return_exceptions=True)
            self.assertEqual(second.result().json()["threads"][0]["title"], "alpha")
            self.assertEqual(sum(method == "thread/list" for method, _ in wire.calls), 1)
            self.assertEqual((await self.a.get(path)).status_code, 200)
            self.assertEqual(sum(method == "thread/list" for method, _ in wire.calls), 2)
            self.assertFalse(self.app.state.read_budget.targets)
            wire.pause_catalog.clear()
            first = asyncio.create_task(self.a.get(path))
            second = asyncio.create_task(other_device.get(path))
            try:
                async with asyncio.timeout(2):
                    while self.app.state.read_budget.targets.get(target) != 2:
                        await asyncio.sleep(0)
                device = self.app.state.auth.identity(token)
                self.app.state.repository.revoke(device.user_id, device.device_id)
            finally:
                wire.pause_catalog.set()
                await asyncio.gather(first, second, return_exceptions=True)
            self.assertEqual(first.result().status_code, 200)
            self.assertEqual(second.result().status_code, 403)
            self.assertNotIn("alpha", second.result().text)
            self.assertEqual(sum(method == "thread/list" for method, _ in wire.calls), 3)
            self.assertFalse(self.app.state.read_budget.targets)

    async def test_owner_feed_delivers_native_changes_to_each_listener(self):
        from codex_rc.central.events import OwnerEvents

        target = self.ids[0]
        manager = self.runtime.active[target].manager
        feed = OwnerEvents(self.runtime, self.identity)
        listeners = [asyncio.Event(), asyncio.Event()]
        feed.listeners.update(listeners)
        try:
            await asyncio.wait_for(feed.ready.wait(), 1)
            for event in listeners:
                event.clear()
            self.assertIn(feed.changed, manager.watchers)
            manager.catalog_changed()
            await asyncio.wait_for(asyncio.gather(*(event.wait() for event in listeners)), 1)
            self.assertEqual(feed.versions[target]["catalogRevision"], manager.catalog_revision)
        finally:
            feed.task.cancel()
            await asyncio.gather(feed.task, return_exceptions=True)
        self.assertNotIn(feed.changed, manager.watchers)

    async def test_active_projection_precedes_history_and_bounded_page_scopes_limit(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        wire = self.wires["alpha"]
        manager = self.runtime.active[target].manager
        await manager.scan()
        wire.calls.clear()
        active = await self.a.get(base + "/active-threads")
        self.assertEqual(active.status_code, 200)
        self.assertEqual(active.json()["loadedIds"], [T])
        self.assertEqual(active.json()["threads"][0]["title"], "alpha")
        self.assertIsNone(active.json()["nextCursor"])
        self.assertEqual(wire.calls, [])
        self.assertEqual((await self.b.get(base + "/active-threads")).status_code, 404)
        self.assertEqual(
            (await self.a.get(base + "/active-threads", headers={"X-RC-Device": "foreign"})).status_code,
            401,
        )
        history = await self.a.get(base + "/threads")
        self.assertEqual(history.status_code, 200)
        native = next(params for method, params in wire.calls if method == "thread/list")
        self.assertEqual(native["limit"], 30)
        self.assertTrue(native["currentAccountOnly"])
        cursor = history.json()["nextCursor"]
        self.assertEqual(
            (await self.a.get(base + "/threads", params={"cursor": cursor, "limit": 20})).status_code, 409
        )
        self.assertEqual((await self.a.get(base + "/threads", params={"limit": 101})).status_code, 422)
        self.assertFalse(any(method == "thread/resume" for method, _ in wire.calls))
        manager = self.runtime.active[target].manager
        manager.verified.discard(T)
        self.assertEqual((await self.a.get(base + "/active-threads")).json()["threads"], [])

    async def test_aggregate_same_thread_ids_scoped_cursors_and_history(self):
        paths = ["/api/v2/targets/" + t for t in self.ids]
        result = await self.a.get("/api/v2/threads")
        self.assertEqual(result.status_code, 200)
        rows = result.json()["items"]
        self.assertEqual({g["page"]["threads"][0]["title"] for g in rows}, {"alpha", "beta"})
        self.assertTrue(all(g["page"]["loadedIds"] == [T] for g in rows))
        self.assertEqual((await self.b.get("/api/v2/threads")).json()["items"], [])
        self.assertEqual(
            (await self.a.get("/api/v2/threads", headers={"X-RC-Device": "other-device"})).status_code, 401
        )
        page = (await self.a.get(paths[0] + "/threads")).json()
        cursor = page["nextCursor"]
        self.assertEqual(
            (await self.a.get(paths[0] + "/threads", params={"cursor": cursor})).status_code, 200
        )
        for url, params in (
            (paths[1] + "/threads", {"cursor": cursor}),
            (paths[0] + "/threads", {"cursor": cursor, "search": "other"}),
            (paths[0] + f"/threads/{T}/transcript", {"cursor": cursor}),
        ):
            self.assertEqual((await self.a.get(url, params=params)).status_code, 409)
        self.assertEqual(
            (
                await self.a.get(paths[0] + "/threads", params={"archived": "true", "cursor": cursor})
            ).status_code,
            409,
        )
        archive = (await self.a.get(paths[0] + "/threads", params={"archived": "true"})).json()
        self.assertEqual(archive["loadedIds"], [])
        for path, name in zip(paths, ("alpha", "beta")):
            url = path + f"/threads/{T}/transcript"
            self.assertEqual((await self.b.get(url)).status_code, 404)
            turn = (await self.a.get(url)).json()["turns"][0]
            self.assertEqual(turn["items"][0]["text"], name)
            self.assertEqual(turn["durationMs"], 330000)
            self.assertEqual(turn["completedAt"], 1330)
            self.assertEqual((await self.a.get(path + "/threads/foreign/transcript")).status_code, 404)
            for _ in range(2):
                self.assertEqual((await self.a.get(path + "/limits")).status_code, 200)
            self.assertEqual(sum(m == "account/rateLimits/read" for m, _ in self.wires[name].calls), 1)
            self.assertFalse(any(m == "thread/resume" for m, _ in self.wires[name].calls))

    async def test_target_failure_keeps_peer_and_models_and_directories_are_scoped(self):
        self.wires["alpha"].fail_catalog = True
        groups = (await self.a.get("/api/v2/threads")).json()["items"]
        self.assertEqual([g["available"] for g in groups], [False, True])
        failed = await self.a.get("/api/v2/targets/" + self.ids[0] + "/threads")
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.json()["code"], "TARGET_READ_UNAVAILABLE")
        path = "/api/v2/targets/" + self.ids[1]
        dirs = (await self.a.get(path + "/directories")).json()
        self.assertEqual(dirs["paths"], ["/workspace/test"])
        self.assertEqual(
            (await self.a.get(path + "/threads", params={"cursor": dirs["nextCursor"]})).status_code, 409
        )
        self.assertEqual((await self.b.get(path + "/directories")).status_code, 404)
        models = await self.a.get(path + f"/threads/{T}/models")
        self.assertEqual(models.status_code, 200)
        self.assertEqual(models.json()["items"][0]["model"], "fixture")

    async def test_revoke_during_upstream_read_discards_reply(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        wire.pause = asyncio.Event()
        task = asyncio.create_task(self.a.get(f"/api/v2/targets/{target}/threads/{T}/transcript"))
        async with asyncio.timeout(2):
            while not any(m == "thread/items/list" for m, _ in wire.calls):
                await asyncio.sleep(0.01)
        with self.runtime.registry.repo.db() as db:
            approval = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (target,)).fetchone()[
                0
            ]
        self.runtime.registry.revoke(approval)
        wire.pause.set()
        reply = await task
        self.assertEqual(reply.status_code, 404)
        self.assertNotIn("alpha", reply.text)
        self.assertEqual(
            [g["targetId"] for g in (await self.a.get("/api/v2/threads")).json()["items"]], [self.ids[1]]
        )

    async def test_private_business_requests_authorize_without_frontend_identity_preflight(self):
        """Each business endpoint is its own authority, not a prior browser GET."""
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        thread = base + f"/threads/{T}"
        headers = {"X-RC-Device": self.identity.device_id}
        paths = (
            base + "/threads",
            base + "/pending",
            thread + "/transcript",
            thread + "/control",
            thread + "/interactions",
            base + "/operations?threadId=" + T,
            base + "/preferences",
            base + "/limits",
        )
        for path in paths:
            with self.subTest(path=path.rsplit("/", 1)[-1]):
                self.assertEqual((await self.a.get(path, headers=headers)).status_code, 200)
                self.assertEqual(
                    (await self.a.get(path, headers={"X-RC-Device": "fixture-other-device"})).status_code,
                    401,
                )
                self.assertEqual((await self.b.get(path)).status_code, 404)
        wire = self.wires["alpha"]
        before = len(wire.calls)
        response = await self.a.post(
            thread + "/messages",
            headers={"X-RC-Device": "fixture-other-device"},
            json={
                "connectionEpoch": self.runtime.active[target].manager.epoch,
                "operationId": str(uuid4()),
                "text": "synthetic-only",
                "expectedTurnId": None,
            },
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(len(wire.calls), before)

    async def test_revoked_device_cannot_receive_late_read_even_with_owner_peer_online(self):
        target = self.ids[0]
        path = f"/api/v2/targets/{target}/threads/{T}/transcript"
        entry = self.runtime.active[target]
        repo = self.app.state.repository
        token = "fixture-second-owner-device"
        repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        peer = self.app.state.auth.identity(token)
        wire = self.wires["alpha"]
        wire.pause = asyncio.Event()
        observed = len(wire.calls)
        task = asyncio.create_task(self.a.get(path, headers={"X-RC-Device": self.identity.device_id}))
        async with asyncio.timeout(2):
            while not any(method == "thread/items/list" for method, _ in wire.calls[observed:]):
                await asyncio.sleep(0.01)
        repo.revoke(self.identity.user_id, self.identity.device_id)
        wire.pause.set()
        reply = await task
        self.assertIn(reply.status_code, (401, 403))
        self.assertNotIn("turns", reply.json())
        self.assertEqual((await self.a.get(path)).status_code, 401)
        async with httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin, "X-RC-Device": peer.device_id},
            cookies={COOKIE: token},
        ) as web:
            self.assertEqual((await web.get(path)).status_code, 200)
        self.assertIs(self.runtime.active[target], entry)

    async def test_changed_account_invalidates_slow_read_cursor_and_queued_notifications(self):
        from codex_rc.central.notifications import Notice

        target = self.ids[0]
        base = "/api/v2/targets/" + target
        cursor = (await self.a.get(base + "/threads")).json()["nextCursor"]
        entry = self.runtime.active[target]
        epoch = entry.manager.epoch
        wire = self.wires["alpha"]
        push = self.app.state.push
        notice = Notice(self.identity, target, epoch, "fixture-scope", "attention", T)
        disconnected = Notice(
            self.identity, target, epoch, "fixture-scope", "connection", None, entry.operation
        )
        self.assertTrue(push.still_current(notice))
        wire.pause = asyncio.Event()
        read = asyncio.create_task(self.a.get(base + "/threads/" + T + "/transcript"))
        async with asyncio.timeout(3):
            while not any(method == "thread/items/list" for method, _ in wire.calls):
                await asyncio.sleep(0.01)
            await wire.q.put(json.dumps({"method": "account/updated", "params": {}}))
            while entry.manager.epoch == epoch:
                await asyncio.sleep(0.01)
        wire.pause.set()
        response = await read
        self.assertIn(response.status_code, (409, 503))
        self.assertNotIn("alpha", response.text)
        self.assertFalse(push.still_current(notice))
        async with asyncio.timeout(4):
            while target in self.runtime.active:
                await asyncio.sleep(0.02)
        self.assertTrue(push.still_current(disconnected))
        result = await self.a.post(
            base + "/connect", json={"method": "password", "password": "fixture", "operationId": str(uuid4())}
        )
        self.assertEqual(result.status_code, 202)
        self.assertFalse(push.still_current(disconnected))
        async with asyncio.timeout(4):
            while not self.runtime.active[target].online:
                await asyncio.sleep(0.02)
        self.assertEqual((await self.a.get(base + "/threads", params={"cursor": cursor})).status_code, 409)
        self.assertEqual((await self.a.get(base + "/threads/" + T + "/interactions")).json()["pending"], [])
        self.assertFalse(push.still_current(notice))
        self.assertEqual((await self.a.get(f"/api/v2/targets/{self.ids[1]}/threads")).status_code, 200)

    async def test_explicit_control_scoped_resume_message_and_interrupt(self):
        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"

        def op(**values):
            return {"connectionEpoch": epoch, "operationId": str(uuid4()), **values}

        catalog = (await self.a.get(f"/api/v2/targets/{target}/threads")).json()
        self.assertIn(T, catalog["loadedIds"])
        preview = (await self.a.get(base + "/control")).json()["thread"]
        self.assertFalse(preview["attached"])
        profiles = await self.a.get(base + "/permission-profiles")
        self.assertEqual(profiles.status_code, 409)
        self.assertEqual(profiles.json()["detail"], "请先接入此会话。")
        self.assertFalse(any(method == "thread/resume" for method, _ in self.wires["alpha"].calls))
        body = op()
        self.assertEqual((await self.b.post(base + "/resume", json=body)).status_code, 404)
        outdated = await self.a.post(base + "/resume", json={**body, "connectionEpoch": "stale"})
        self.assertEqual(outdated.status_code, 409)
        self.assertEqual(outdated.json()["code"], "STALE_SCOPE")
        self.assertTrue(outdated.json()["requestId"])
        response = await self.a.post(base + "/resume", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json(), response.json())
        self.assertEqual(sum(method == "thread/resume" for method, _ in self.wires["alpha"].calls), 1)
        control = (await self.a.get(base + "/control")).json()
        self.assertTrue(control["thread"]["attached"])
        self.assertTrue(control["thread"]["canSend"])
        text = "synthetic manual fixture"
        message = op(text=text, expectedTurnId=None)
        result = await self.a.post(base + "/messages", json=message)
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual((await self.a.post(base + "/messages", json=message)).json(), result.json())
        self.assertEqual(
            (await self.a.post(base + "/messages", json={**message, "text": "different"})).status_code, 409
        )
        stale = await self.a.post(base + "/messages", json=op(text="fixture", expectedTurnId="stale-turn"))
        self.assertEqual(stale.json()["state"], "rejected")
        steered = await self.a.post(
            base + "/messages", json=op(text="fixture follow-up", expectedTurnId="fixture-turn")
        )
        self.assertEqual(steered.json()["state"], "confirmed", steered.text)
        stopped = await self.a.post(base + "/interrupt", json=op(expectedTurnId="fixture-turn"))
        self.assertEqual(stopped.json()["state"], "confirmed", stopped.text)
        self.assertEqual(
            [m for m, _ in self.wires["alpha"].calls if m.startswith("turn/")],
            ["turn/start", "turn/steer", "turn/interrupt"],
        )
        self.assertFalse(
            any(m.startswith("turn/") or m == "thread/resume" for m, _ in self.wires["beta"].calls)
        )
        self.assertNotIn(text.encode(), self.runtime.registry.repo.path.read_bytes())

    async def test_unknown_operation_blocks_replay_until_review(self):
        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        operation = lambda **fields: {"connectionEpoch": epoch, "operationId": str(uuid4()), **fields}
        self.assertEqual((await self.a.post(base + "/resume", json=operation())).json()["state"], "confirmed")
        self.wires["alpha"].fail_write = True
        body = operation(text="fixture unknown", expectedTurnId=None)
        result = await self.a.post(base + "/messages", json=body)
        self.assertEqual(result.json()["state"], "unknown", result.text)
        self.assertEqual((await self.a.post(base + "/messages", json=body)).json(), result.json())
        self.assertEqual(
            (
                await self.a.post(base + "/messages", json=operation(text="fixture", expectedTurnId=None))
            ).status_code,
            409,
        )
        path = f"/api/v2/targets/{target}/operations/{body['operationId']}"
        self.assertEqual((await self.b.get(path)).status_code, 404)
        self.assertEqual((await self.b.post(path + "/review")).status_code, 404)
        review = (await self.a.post(path + "/review")).json()
        self.assertTrue(review["reviewed"])
        self.assertEqual(review["state"], "unknown")
        self.assertEqual(sum(m == "turn/start" for m, _ in self.wires["alpha"].calls), 1)
        self.assertEqual((await self.a.get(path)).json(), review)

    async def test_account_scoped_journal_changes_device_reconnects_and_switches_accounts(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        epoch = self.runtime.active[target].manager.epoch
        first, second = str(uuid4()), str(uuid4())
        for op in (first, second):
            response = await self.a.post(
                base + f"/threads/{T}/resume", json={"connectionEpoch": epoch, "operationId": op}
            )
            self.assertEqual(response.json()["state"], "confirmed")
        history = base + "/operation-history"
        cursor = (await self.a.get(history, params={"limit": 1})).json()["nextCursor"]
        repo = self.runtime.registry.repo
        with repo.db() as db:
            row = db.execute("SELECT * FROM central_operations WHERE operation_id=?", (first,)).fetchone()
            self.assertEqual((row["actor_device"], row["origin_epoch"]), (self.identity.device_id, epoch))
            self.assertRegex(row["account_scope"], r"^[0-9a-f]{64}$")
        token = "fixture-second-device"
        repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        async with httpx.AsyncClient(
            base_url=self.origin, transport=httpx.ASGITransport(app=self.app), cookies={COOKIE: token}
        ) as device:
            self.assertEqual((await device.get(base + "/operations/" + first)).json()["threadId"], T)
        await self.a.post(base + "/disconnect")
        self.assertEqual((await self.a.get(history)).json()["items"], [])
        self.assertEqual((await self.a.get(base + "/operations/" + first)).status_code, 404)
        response = await self.a.post(
            base + "/connect", json={"method": "password", "password": "fixture", "operationId": str(uuid4())}
        )
        self.assertEqual(response.status_code, 202)
        async with asyncio.timeout(4):
            while not self.runtime.active[target].online:
                await asyncio.sleep(0.01)
        self.assertEqual(len((await self.a.get(history)).json()["items"]), 2)
        self.assertEqual((await self.a.get(history, params={"cursor": cursor})).status_code, 409)
        cursor = (await self.a.get(history, params={"limit": 1})).json()["nextCursor"]
        self.wires["alpha"].account_id = "another-fixture-account"
        self.runtime.active[target].usage.cache.clear()
        self.assertEqual((await self.a.get(history, params={"cursor": cursor})).status_code, 409)
        self.assertEqual((await self.a.get(history)).json()["items"], [])
        self.assertEqual((await self.a.get(base + "/operations", params={"threadId": T})).json()["items"], [])
        self.assertEqual((await self.a.get(base + "/operations/" + first)).status_code, 404)

    async def test_unknown_native_identity_and_legacy_explicit_review(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        entry = self.runtime.active[target]
        epoch = entry.manager.epoch
        self.wires["alpha"].account_id = None
        entry.usage.cache.clear()
        resume = base + f"/threads/{T}/resume"
        op = str(uuid4())
        body = {"connectionEpoch": epoch, "operationId": op}
        self.assertEqual((await self.a.post(resume, json=body)).json()["state"], "confirmed")
        record = base + "/operations/" + op
        self.assertEqual((await self.a.get(record)).json()["threadId"], T)
        self.wires["alpha"].account_id = "identified-without-reconnect"
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(record)).status_code, 404)
        self.assertEqual((await self.a.get(base + "/operation-history")).json()["items"], [])
        repo = self.runtime.registry.repo
        with repo.db(write=True) as db:
            row = db.execute(
                "SELECT account_scope,origin_epoch FROM central_operations WHERE operation_id=?", (op,)
            ).fetchone()
            self.assertEqual(tuple(row), (None, epoch))
            # Migrated records retain their original Web owner and have no native account or epoch.
            db.execute(
                "UPDATE central_operations SET state='unknown', origin_epoch=NULL,actor_device=NULL WHERE operation_id=?",
                (op,),
            )
        self.wires["alpha"].account_id = "new-fixture-account"
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(base + "/operation-history")).json()["items"], [])
        self.assertEqual(
            (await self.a.post(resume, json={**body, "operationId": str(uuid4())})).status_code, 409
        )
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wires["alpha"].calls), 1)
        await self.a.post(base + "/disconnect")
        self.assertIsNone((await self.a.get(record)).json()["threadId"])
        self.assertEqual((await self.b.post(record + "/review")).status_code, 404)
        reviewed = (await self.a.post(record + "/review")).json()
        self.assertEqual(
            (reviewed["state"], reviewed["reviewed"], reviewed["threadId"]), ("unknown", True, None)
        )

    async def test_web_target_removal_audit_failure_preserves_live_authorization(self):
        target = self.ids[0]
        repo = self.runtime.registry.repo
        with repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fixture_remove BEFORE INSERT ON audit WHEN NEW.action='target.remove'
                       BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        path = "/api/v2/targets/" + target
        self.assertEqual((await self.a.delete(path)).status_code, 503)
        self.assertEqual((await self.a.get(path + "/threads")).status_code, 200)
        with repo.db(write=True) as db:
            db.execute("DROP TRIGGER fixture_remove")
        self.assertEqual((await self.a.delete(path)).status_code, 200)
        self.assertEqual((await self.a.get(path + "/threads")).status_code, 404)
        with repo.db() as db:
            rows = db.execute(
                "SELECT user_id,device_id FROM audit WHERE object_id=? AND action='target.remove'", (target,)
            ).fetchall()
            self.assertEqual([tuple(row) for row in rows], [(self.identity.user_id, self.identity.device_id)])

    async def test_audit_failure_after_upstream_delivery_blocks_replay_and_recovers_unknown(self):
        from codex_rc.central.controls import CentralOperations

        target = self.ids[0]
        base = "/api/v2/targets/" + target
        repo = self.runtime.registry.repo
        body = {"operationId": str(uuid4()), "connectionEpoch": self.runtime.active[target].manager.epoch}
        with repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fixture_audit_fail BEFORE INSERT ON audit WHEN NEW.outcome='confirmed'
                          BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        url = base + f"/threads/{T}/resume"
        self.assertEqual((await self.a.post(url, json=body)).status_code, 503)
        self.assertEqual((await self.a.post(url, json=body)).json()["state"], "submitting")
        with repo.db(write=True) as db:
            db.execute("DROP TRIGGER fixture_audit_fail")
        CentralOperations(self.runtime.registry, b"d" * 32)
        self.assertEqual((await self.a.post(url, json=body)).json()["state"], "unknown")
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wires["alpha"].calls), 1)
        review = base + "/operations/" + body["operationId"] + "/review"
        for _ in range(2):
            self.assertTrue((await self.a.post(review)).json()["reviewed"])
        with repo.db() as db:
            rows = db.execute(
                "SELECT action,outcome,user_id,device_id FROM audit WHERE operation_id=? ORDER BY id",
                (body["operationId"],),
            ).fetchall()
        self.assertEqual(
            [(r["action"], r["outcome"]) for r in rows],
            [("thread.resume", "submitting"), ("thread.resume", "unknown"), ("operation.review", "success")],
        )
        self.assertTrue(
            all(
                (r["user_id"], r["device_id"]) == (self.identity.user_id, self.identity.device_id)
                for r in rows
            )
        )

    async def test_fast_native_confirmation_wins_over_http_and_disconnect(self):
        from codex_rc.central.controls import CentralOperations

        repo = self.runtime.registry.repo
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        epoch = self.runtime.active[target].manager.epoch
        await self.a.post(base + "/resume", json={"operationId": str(uuid4()), "connectionEpoch": epoch})
        mgr = self.runtime.active[target].manager
        mgr.event(
            {
                "id": 7,
                "method": "item/commandExecution/requestApproval",
                "params": {"threadId": T, "availableDecisions": ["decline"], "command": "fixture"},
            },
            mgr.last_seq + 1,
        )
        key = next(iter(mgr.states[T].pending))
        wire = self.wires["alpha"]
        send = wire.send

        async def immediate(raw):
            await send(raw)
            packet = json.loads(raw)
            if "result" in packet and "method" not in packet:
                mgr.event(
                    {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 7}},
                    mgr.last_seq + 1,
                )

        wire.send = immediate
        op = str(uuid4())
        result = await self.a.post(
            base + f"/interactions/{key}/responses",
            json={"operationId": op, "connectionEpoch": epoch, "choice": "decline"},
        )
        self.assertEqual(result.json()["state"], "confirmed")
        journal = CentralOperations(self.runtime.registry, b"d" * 32)
        journal.confirmed_interaction(target, op)
        journal.connection_lost(target)
        with repo.db() as db:
            self.assertEqual(
                [
                    r[0]
                    for r in db.execute("SELECT outcome FROM audit WHERE operation_id=? ORDER BY id", (op,))
                ],
                ["submitting", "confirmed"],
            )

    async def test_unfinished_journal_becomes_unknown_on_restart(self):
        from codex_rc.central.controls import CentralOperations

        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        body = {"connectionEpoch": epoch, "operationId": str(uuid4())}
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        with self.runtime.registry.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET state='submitting' WHERE operation_id=?",
                (body["operationId"],),
            )
        CentralOperations(self.runtime.registry, b"d" * 32)
        result = (await self.a.post(base + "/resume", json=body)).json()
        self.assertEqual(result["state"], "unknown")
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wires["alpha"].calls), 1)

    async def test_target_create_checks_directory_and_never_replays(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch

        def body(cwd="/workspace/test", **extra):
            return {"cwd": cwd, "operationId": str(uuid4()), "connectionEpoch": epoch, **extra}

        self.assertEqual((await self.b.post(base + "/threads", json=body())).status_code, 404)
        self.assertEqual(
            (await self.a.post(base + "/threads", json=body(connectionEpoch="stale"))).status_code, 409
        )
        bad = await self.a.post(base + "/threads", json=body("/workspace/unknown"))
        self.assertEqual(bad.json()["state"], "rejected")
        self.assertFalse(any(method == "fs/getMetadata" for method, _ in wire.calls))
        wire.directory_info = {"isDirectory": True, "isFile": False, "isSymlink": True}
        self.assertEqual((await self.a.post(base + "/threads", json=body())).json()["state"], "rejected")
        self.assertFalse(any(method == "thread/start" for method, _ in wire.calls))
        wire.directory_info["isSymlink"] = False
        payload = body()
        created = (await self.a.post(base + "/threads", json=payload)).json()
        self.assertEqual(created["state"], "confirmed")
        ident = created["threadId"]
        self.assertNotEqual(ident, T)
        self.assertEqual((await self.a.post(base + "/threads", json=payload)).json(), created)
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/start"],
            [{"cwd": "/workspace/test"}],
        )
        self.assertFalse(any(method == "turn/start" for method, _ in wire.calls))
        self.assertFalse(any(method == "thread/start" for method, _ in self.wires["beta"].calls))
        self.assertEqual(
            (await self.a.get(base + "/threads/" + ident + "/control")).json()["thread"]["id"], ident
        )
        catalog = (await self.a.get(base + "/threads")).json()
        self.assertIn(ident, {row["id"] for row in catalog["threads"]})
        self.assertIn(ident, catalog["loadedIds"])
        self.assertEqual((await self.a.get(base + "/operations")).json()["items"][0], created)
        self.assertEqual(
            (await self.a.get(base + "/operations", params={"threadId": ident})).json()["items"], [created]
        )
        wire.fail_create = True
        fail_body = body()
        unknown = (await self.a.post(base + "/threads", json=fail_body)).json()
        self.assertEqual(unknown["state"], "unknown")
        self.assertIsNone(unknown["threadId"])
        count = sum(method == "thread/start" for method, _ in wire.calls)
        self.assertEqual((await self.a.post(base + "/threads", json=fail_body)).json(), unknown)
        self.assertEqual((await self.a.post(base + "/threads", json=body())).status_code, 409)
        self.assertEqual(sum(method == "thread/start" for method, _ in wire.calls), count)
        self.assertEqual(
            (
                await self.b.post(base + "/operations/" + unknown["operationId"] + "/review", json={})
            ).status_code,
            404,
        )
        reviewed = (
            await self.a.post(base + "/operations/" + unknown["operationId"] + "/review", json={})
        ).json()
        self.assertTrue(reviewed["reviewed"])

    async def test_windows_workspace_catalog_preserves_native_path_and_checks_authorization(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        entry = self.runtime.active[target]
        entry.windows = True
        wire = self.wires["alpha"]
        wire.cwd = r"C:\Projects\Fixture"
        folders = await self.a.get(base + "/directories")
        self.assertEqual(folders.status_code, 200, folders.text)
        self.assertEqual(folders.json()["paths"], [wire.cwd])

        async def create(cwd):
            return await self.a.post(
                base + "/threads",
                json={
                    "cwd": cwd,
                    "operationId": str(uuid4()),
                    "connectionEpoch": entry.manager.epoch,
                },
            )

        for cwd in (r"C:relative", r"C:\Projects\..\other", r"\\host\share\folder", r"C:\Projects\outside"):
            self.assertEqual((await create(cwd)).json()["state"], "rejected")
        self.assertFalse(any(method == "fs/getMetadata" for method, _ in wire.calls))
        created = await create(wire.cwd)
        self.assertEqual(created.json()["state"], "confirmed", created.text)
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/start"], [{"cwd": wire.cwd}]
        )

    async def test_target_lifecycle_simulated_only_and_confirmed_scope(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch

        def body(**extra):
            return {"operationId": str(uuid4()), "connectionEpoch": epoch, **extra}

        self.assertEqual((await self.b.post(base + "/rename", json=body(name="Renamed"))).status_code, 404)
        renamed = (await self.a.post(base + "/rename", json=body(name="Renamed"))).json()
        self.assertEqual(renamed["state"], "confirmed")
        self.assertEqual(wire.name, "Renamed")
        wire.active_turn = "fixture-active"
        self.assertEqual((await self.a.post(base + "/archive", json=body())).json()["state"], "rejected")
        self.assertEqual(
            (await self.a.request("DELETE", base, json=body(confirmId=T))).json()["state"], "rejected"
        )
        self.assertFalse(any(method in {"thread/archive", "thread/delete"} for method, _ in wire.calls))
        wire.active_turn = None
        archived = (await self.a.post(base + "/archive", json=body())).json()
        self.assertEqual(archived["state"], "confirmed")
        self.assertIn(T, wire.archived)
        restored = (await self.a.post(base + "/unarchive", json=body())).json()
        self.assertEqual(restored["state"], "confirmed")
        self.assertNotIn(T, wire.archived)
        self.assertEqual(
            (await self.a.request("DELETE", base, json=body(confirmId="wrong"))).status_code, 422
        )
        payload = body(confirmId=T)
        deleted = (await self.a.request("DELETE", base, json=payload)).json()
        self.assertEqual(deleted["state"], "confirmed")
        self.assertEqual((await self.a.request("DELETE", base, json=payload)).json(), deleted)
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/delete"], [{"threadId": T}]
        )
        self.assertFalse(any(method == "thread/delete" for method, _ in self.wires["beta"].calls))

    async def test_delete_preflight_counts_related_live_references_only(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        base = f"/api/v2/targets/{target}"
        epoch = self.runtime.active[target].manager.epoch
        child, fork, unrelated, attached = (str(uuid4()) for _ in range(4))
        wire.relationships = {
            child: dict(metadata(child, {"type": "active"}), parentThreadId=T),
            fork: dict(metadata(fork, {"type": "idle"}), forkedFromId=T),
            unrelated: metadata(unrelated, {"type": "active"}),
            attached: dict(metadata(attached, {"type": "notLoaded"}), attachedToThreadId=T),
        }
        wire.archived.add(attached)
        wire.unloaded.add(attached)

        def attempt():
            return {"connectionEpoch": epoch, "operationId": str(uuid4()), "confirmId": T}

        payload = attempt()
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=payload)).json()
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(result["deleteBlock"], {"reason": "active_references", "activeReferenceCount": 2})
        self.assertNotIn(child, json.dumps(result))
        self.assertNotIn(fork, json.dumps(result))
        self.assertEqual(
            (await self.a.request("DELETE", base + "/threads/" + T, json=payload)).json(), result
        )
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))
        self.assertFalse(any(m == "turn/interrupt" for m, _ in wire.calls))

        # Both live references are released, but an archived attached thread
        # remains a durable dependency even with zero active references.
        wire.relationships[child]["status"] = {"type": "notLoaded"}
        wire.relationships[fork]["status"] = {"type": "notLoaded"}
        wire.unloaded.update({child, fork})
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=attempt())).json()
        self.assertEqual(result["deleteBlock"], {"reason": "attached_dependency", "activeReferenceCount": 0})
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))

        # The count is recomputed for every explicit attempt. A native external
        # writer can still deny deletion even when the observable count is zero.
        wire.relationships.pop(attached)
        wire.fail_delete = {"code": -32600, "message": f"thread {child} already has an active writer"}
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=attempt())).json()
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(
            result["deleteBlock"], {"reason": "occupied_elsewhere", "activeReferenceCount": None}
        )
        self.assertEqual(sum(m == "thread/delete" for m, _ in wire.calls), 1)
        wire.fail_delete = False
        # Simulation only: zero observable references, native confirmation.
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=attempt())).json()
        self.assertEqual(result["state"], "confirmed")
        self.assertIn(T, wire.deleted)
        self.assertFalse(any(m == "thread/delete" for m, _ in self.wires["beta"].calls))

    async def test_batch_delete_reports_occupancy_without_submitting_native_delete(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        child = str(uuid4())
        wire.relationships[child] = dict(metadata(child, {"type": "idle"}), parentThreadId=T)
        response = await self.a.post(
            f"/api/v2/targets/{target}/batch",
            json={
                "connectionEpoch": epoch,
                "action": "delete",
                "confirmed": True,
                "items": [{"threadId": T, "operationId": str(uuid4())}],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["items"][0]
        self.assertEqual(item["state"], "rejected")
        self.assertEqual(item["deleteBlock"], {"reason": "active_references", "activeReferenceCount": 1})
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))

    async def test_native_delete_refusals_are_rejected_without_unknown_block(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        dependency = "11111111-2222-3333-4444-555555555555"
        refusals = [
            f"thread {dependency} already has an active writer",
            "live internal threads can only be removed by their owner",
            f"cannot delete thread while attached thread {dependency} exists; delete the attached thread first",
            f"cannot delete thread {dependency}: forked history still references it",
            f"thread is not persisted and cannot be deleted: {dependency}",
        ]
        for i, message in enumerate(refusals, 1):
            wire.fail_delete = {"code": -32600, "message": message}
            payload = {"connectionEpoch": epoch, "operationId": str(uuid4()), "confirmId": T}
            response = await self.a.request("DELETE", base, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["state"], "rejected")
            self.assertNotIn(dependency, response.text)
            self.assertEqual((await self.a.request("DELETE", base, json=payload)).json(), response.json())
            self.assertEqual(sum(method == "thread/delete" for method, _ in wire.calls), i)
            self.assertNotIn(T, wire.deleted)
        # The numeric invalid-request code alone is not conclusive: the store
        # can fail later during a partial deletion. Preserve the old hard guard.
        wire.fail_delete = {"code": -32600, "message": "failed to locate thread id after initial cleanup"}
        payload = {"connectionEpoch": epoch, "operationId": str(uuid4()), "confirmId": T}
        response = await self.a.request("DELETE", base, json=payload)
        self.assertEqual(response.json()["state"], "unknown")
        self.assertEqual((await self.a.request("DELETE", base, json=payload)).json(), response.json())
        next_payload = {**payload, "operationId": str(uuid4())}
        self.assertEqual((await self.a.request("DELETE", base, json=next_payload)).status_code, 409)
        self.assertEqual(sum(method == "thread/delete" for method, _ in wire.calls), len(refusals) + 1)
        self.assertNotIn(T, wire.deleted)
        self.assertFalse(any(m == "thread/delete" for m, _ in self.wires["beta"].calls))

    async def test_scoped_interactions_are_manual_and_confirmed_by_native_event(self):
        alpha, beta = self.ids
        bases = [f"/api/v2/targets/{target}/threads/{T}" for target in self.ids]
        epochs = [self.runtime.active[target].manager.epoch for target in self.ids]
        for base, epoch in zip(bases, epochs):
            before = (await self.a.get(base + "/interactions")).json()
            self.assertFalse(before["attached"])
            self.assertEqual(before["pending"], [])
            self.assertEqual(
                (
                    await self.a.post(
                        base + "/resume", json={"connectionEpoch": epoch, "operationId": str(uuid4())}
                    )
                ).json()["state"],
                "confirmed",
            )

        def request(req_id, method, params):
            return json.dumps({"id": req_id, "method": method, "params": {"threadId": T, **params}})

        for name in ("alpha", "beta"):
            await self.wires[name].q.put(
                request(
                    42,
                    "item/commandExecution/requestApproval",
                    {
                        **(
                            {"networkApprovalContext": {"host": "example.invalid", "protocol": "https"}}
                            if name == "alpha"
                            else {"command": "printf fixture", "cwd": "/fixture"}
                        ),
                        "availableDecisions": ["accept", "decline"],
                    },
                )
            )
        async with asyncio.timeout(2):
            while not all(self.runtime.active[t].manager.states[T].pending for t in self.ids):
                await asyncio.sleep(0.01)
        first, second = [(await self.a.get(base + "/interactions")).json() for base in bases]
        key, other_key = first["pending"][0]["key"], second["pending"][0]["key"]
        self.assertNotEqual(key, other_key)
        self.assertEqual(first["pending"][0]["title"], "网络访问审批")
        self.assertNotIn("contextIncomplete", first["pending"][0])
        self.assertEqual(first["pending"][0]["options"], ["accept", "decline"])
        self.assertEqual((await self.b.get(bases[0] + "/interactions")).status_code, 404)
        catalog = (await self.a.get("/api/v2/targets/" + alpha + "/threads")).json()
        self.assertTrue(catalog["threads"][0]["needsAttention"])
        self.assertEqual(catalog["threads"][0]["pendingKeys"], [key])
        # An unrelated search cannot hide requests from the independent index.
        for target, expected_key, epoch in zip(self.ids, (key, other_key), epochs):
            base = "/api/v2/targets/" + target
            response = await self.a.get(base + "/pending")
            self.assertEqual(response.status_code, 200)
            index = response.json()
            self.assertTrue(index["complete"])
            self.assertEqual(index["targetId"], target)
            self.assertEqual(index["epoch"], epoch)
            self.assertEqual(index["items"][0]["threadId"], T)
            self.assertEqual(index["items"][0]["pendingKeys"], [expected_key])
            self.assertNotIn("command", index["items"][0])
            self.assertEqual((await self.b.get(base + "/pending")).status_code, 404)
        url = bases[0] + "/interactions/" + key + "/responses"
        body = {"connectionEpoch": epochs[0], "operationId": str(uuid4()), "choice": "decline"}
        self.assertEqual((await self.b.post(url, json=body)).status_code, 404)
        self.assertEqual(
            (await self.a.post(url, json={**body, "connectionEpoch": epochs[1]})).status_code, 409
        )
        wrong = await self.a.post(
            bases[1] + "/interactions/" + key + "/responses",
            json={**body, "connectionEpoch": epochs[1], "operationId": str(uuid4())},
        )
        self.assertEqual(wrong.json()["state"], "rejected")
        self.assertFalse(self.wires["alpha"].responses or self.wires["beta"].responses)
        result = (await self.a.post(url, json=body)).json()
        self.assertEqual(result["state"], "awaiting_confirmation")
        # The retired direct-target suite also exercised two devices. Preserve
        # this invariant against the actual shared SSH-target runtime.
        token = "second-approval-fixture-device"
        self.app.state.repository.issue(
            self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600
        )
        async with httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as other_device:
            self.assertEqual(
                (await other_device.get(bases[0] + "/interactions")).json()["pending"][0]["key"], key
            )
            replies = await asyncio.gather(self.a.post(url, json=body), other_device.post(url, json=body))
            self.assertTrue(all(reply.status_code == 200 and reply.json() == result for reply in replies))
        self.assertEqual(self.wires["alpha"].responses, [{"id": 42, "result": {"decision": "decline"}}])
        self.assertFalse(self.wires["beta"].responses)
        self.assertEqual((await self.a.post(url, json={**body, "choice": "accept"})).status_code, 409)
        pending = (await self.a.get(bases[0] + "/interactions")).json()["pending"]
        self.assertTrue(pending[0]["submitted"])
        resolve = json.dumps({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}})
        await self.wires["beta"].q.put(resolve)
        await asyncio.sleep(0)
        record_url = f"/api/v2/targets/{alpha}/operations/{body['operationId']}"
        self.assertEqual((await self.a.get(record_url)).json()["state"], "awaiting_confirmation")
        await self.wires["alpha"].q.put(resolve)
        async with asyncio.timeout(2):
            while (await self.a.get(record_url)).json()["state"] != "confirmed":
                await asyncio.sleep(0.01)
        self.assertEqual((await self.a.get(bases[0] + "/interactions")).json()["pending"], [])
        expired = await self.a.post(url, json={**body, "operationId": str(uuid4())})
        self.assertEqual(expired.json()["state"], "rejected")
        self.assertEqual(len(self.wires["alpha"].responses), 1)
        # Native question answers are explicit and validated by the same domain adapter.
        await self.wires["alpha"].q.put(
            request(
                43,
                "item/tool/requestUserInput",
                {
                    "questions": [
                        {
                            "id": "q",
                            "header": "Fixture",
                            "question": "Choose",
                            "options": [{"label": "A", "description": "A"}],
                        }
                    ],
                },
            )
        )
        async with asyncio.timeout(2):
            while not self.runtime.active[alpha].manager.states[T].pending:
                await asyncio.sleep(0.01)
        question = (await self.a.get(bases[0] + "/interactions")).json()["pending"][0]
        answer_url = bases[0] + "/interactions/" + question["key"] + "/responses"
        answer_body = {"connectionEpoch": epochs[0], "operationId": str(uuid4()), "answers": {"q": ["A"]}}
        result = (await self.a.post(answer_url, json=answer_body)).json()
        self.assertEqual(result["state"], "awaiting_confirmation")
        self.assertEqual(self.wires["alpha"].responses[-1]["result"], {"answers": {"q": {"answers": ["A"]}}})
        await self.runtime.stop(alpha)
        record_url = f"/api/v2/targets/{alpha}/operations/{answer_body['operationId']}"
        self.assertEqual((await self.a.get(record_url)).json()["state"], "unknown")

    async def test_target_settings_details_and_image_inputs_without_queue(self):
        from base64 import b64encode
        from io import BytesIO
        from PIL import Image

        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch

        def op(**extra):
            return {"operationId": str(uuid4()), "connectionEpoch": epoch, **extra}

        # The expanded body budget is restricted to authenticated message uploads.
        large = op(text="fixture", expectedTurnId=None, images=["data:image/png;base64," + "A" * 150000])
        async with httpx.AsyncClient(
            base_url=self.origin, transport=httpx.ASGITransport(app=self.app), headers={"origin": self.origin}
        ) as anonymous:
            self.assertEqual((await anonymous.post(base + "/messages", json=large)).status_code, 401)
            self.assertEqual((await anonymous.patch(base + "/settings", json=large)).status_code, 413)
        self.assertEqual((await self.a.get(base + "/queue")).status_code, 404)
        self.assertEqual((await self.a.post(base + "/resume", json=op())).json()["state"], "confirmed")
        profiles = (await self.a.get(base + "/permission-profiles")).json()
        self.assertEqual([p["allowed"] for p in profiles["items"]], [True, False])
        self.assertEqual(
            (await self.b.patch(base + "/settings", json=op(permissions="fixture-safe"))).status_code, 404
        )
        self.assertEqual(
            (await self.a.patch(base + "/settings", json=op(permissions="fixture-denied"))).json()["state"],
            "rejected",
        )
        self.assertEqual(
            (
                await self.a.patch(base + "/settings", json=op(permissions="fixture-safe", model="fixture"))
            ).status_code,
            422,
        )
        changed = (await self.a.patch(base + "/settings", json=op(permissions="fixture-safe"))).json()
        self.assertEqual(changed["state"], "confirmed")
        self.assertEqual(wire.profile, "fixture-safe")
        self.assertEqual(
            (await self.a.get(base + "/control")).json()["thread"]["permissionProfile"], "fixture-safe"
        )
        self.assertEqual(
            (
                await self.a.patch(
                    base + "/settings", json=op(model="fixture", effort="medium", serviceTier="priority")
                )
            ).json()["state"],
            "confirmed",
        )
        details = (await self.a.get(base + "/details")).json()
        self.assertEqual(details["goal"]["goal"]["objective"], "fixture goal")
        self.assertEqual(details["children"]["items"], [])
        self.assertEqual((await self.a.get(base + "/queue")).status_code, 404)
        self.assertEqual((await self.a.post(base + "/queue", json=op(text="fixture"))).status_code, 404)
        self.assertEqual(len(wire.queue_items), 1)
        self.assertFalse(any(m.startswith("thread/queue/") for m, _ in wire.calls))
        bad = (
            await self.a.post(
                base + "/messages",
                json=op(text="fixture", expectedTurnId=None, images=["https://example.invalid/image.png"]),
            )
        ).json()
        self.assertEqual(bad["state"], "rejected")
        self.assertFalse(any(m == "turn/start" for m, _ in wire.calls))
        stream = BytesIO()
        Image.new("RGB", (2, 2), "white").save(stream, format="PNG")
        image = "data:image/png;base64," + b64encode(stream.getvalue()).decode()
        sent = (
            await self.a.post(
                base + "/messages", json=op(text="fixture image", expectedTurnId=None, images=[image])
            )
        ).json()
        self.assertEqual(sent["state"], "confirmed")
        inputs = next(p["input"] for m, p in wire.calls if m == "turn/start")
        self.assertEqual(inputs[0], {"type": "text", "text": "fixture image"})
        self.assertTrue(inputs[1]["url"].startswith("data:image/jpeg;base64,"))
        self.assertFalse(
            any(
                m.startswith("thread/queue/") or m == "thread/settings/update" or m == "turn/start"
                for m, _ in self.wires["beta"].calls
            )
        )

    async def test_preferences_cas_target_account_and_revocation(self):
        alpha, beta = self.ids
        paths = [f"/api/v2/targets/{target}/preferences" for target in self.ids]
        a, b = [(await self.a.get(path)).json() for path in paths]
        self.assertTrue(a["writable"])
        self.assertNotEqual(a["scope"], b["scope"])
        body = {
            "connectionEpoch": a["epoch"],
            "scope": a["scope"],
            "revision": 0,
            "data": {
                "pins": [T],
                "hidden": [T],
                "manualOrder": [T],
                "seen": {T: "a" * 24},
                "tags": [{"id": "project", "label": "Fixture", "color": "blue", "symbol": "★"}],
                "tagAssignments": {T: ["project"]},
            },
        }
        self.assertEqual((await self.b.patch(paths[0], json=body)).status_code, 404)
        saved = (await self.a.patch(paths[0], json=body)).json()
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(saved["data"]["pins"], [T])
        self.assertEqual(saved["data"]["tagAssignments"], {T: ["project"]})
        entry = self.runtime.active[alpha]
        self.wires["alpha"].has_workspace_routing = False
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(paths[0])).json(), saved)
        self.assertEqual((await self.a.get(paths[1])).json()["data"]["tagAssignments"], {})
        self.assertEqual((await self.a.get(paths[1])).json()["data"]["pins"], [])
        self.assertEqual((await self.a.patch(paths[0], json=body)).status_code, 409)
        self.assertEqual(
            (await self.a.patch(paths[1], json={**body, "connectionEpoch": b["epoch"]})).status_code, 409
        )
        invalid = {**body, "revision": 1, "data": {"pins": ["not-in-account"]}}
        self.assertEqual((await self.a.patch(paths[0], json=invalid)).status_code, 409)
        self.wires["alpha"].account_id = "other-synthetic-account"
        entry.usage.cache.clear()
        changed = (await self.a.get(paths[0])).json()
        self.assertNotEqual(changed["scope"], saved["scope"])
        self.assertEqual(changed["data"]["pins"], [])
        self.assertEqual((await self.a.patch(paths[0], json={**body, "revision": 1})).status_code, 409)
        self.wires["alpha"].account_id = "fixture-account"
        entry.usage.cache.clear()
        entry.manager.on_thread_deleted(T)
        cleaned = (await self.a.get(paths[0])).json()["data"]
        self.assertEqual(cleaned["pins"], [])
        self.assertEqual(cleaned["tagAssignments"], {})
        with self.runtime.registry.repo.db() as db:
            approval = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (alpha,)).fetchone()[
                0
            ]
        self.runtime.registry.revoke(approval)
        with self.runtime.registry.repo.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM central_preferences WHERE target_id=?", (alpha,)).fetchone()[
                    0
                ],
                0,
            )

    async def test_batch_unknown_stops_and_history_cursor_scoped(self):
        alpha, beta = self.ids
        base = f"/api/v2/targets/{alpha}"
        epoch = self.runtime.active[alpha].manager.epoch
        created = (
            await self.a.post(
                base + "/threads",
                json={"connectionEpoch": epoch, "operationId": str(uuid4()), "cwd": "/workspace/test"},
            )
        ).json()["threadId"]
        body = {
            "connectionEpoch": epoch,
            "action": "delete",
            "confirmed": True,
            "items": [
                {"threadId": T, "operationId": str(uuid4())},
                {"threadId": created, "operationId": str(uuid4())},
            ],
        }
        self.assertEqual((await self.b.post(base + "/batch", json=body)).status_code, 404)
        self.assertEqual(
            (await self.a.post(base + "/batch", json={**body, "confirmed": False})).status_code, 422
        )
        self.wires["alpha"].fail_delete = True
        result = (await self.a.post(base + "/batch", json=body)).json()
        self.assertEqual([r["state"] for r in result["items"]], ["unknown", "skipped"])
        calls = [p for method, p in self.wires["alpha"].calls if method == "thread/delete"]
        self.assertEqual(calls, [{"threadId": T}])
        self.assertEqual((await self.a.post(base + "/batch", json=body)).json(), result)
        history = (await self.a.get(base + "/operation-history", params={"limit": 1})).json()
        self.assertEqual(history["items"][0]["state"], "unknown")
        self.assertTrue(history["nextCursor"])
        second = (
            await self.a.get(
                base + "/operation-history", params={"limit": 1, "cursor": history["nextCursor"]}
            )
        ).json()
        self.assertEqual(second["items"][0]["action"], "create")
        self.assertEqual(
            (
                await self.a.get(
                    f"/api/v2/targets/{beta}/operation-history", params={"cursor": history["nextCursor"]}
                )
            ).status_code,
            409,
        )
        self.assertEqual((await self.b.get(base + "/operation-history")).status_code, 404)
        self.assertFalse(any(m == "thread/delete" for m, _ in self.wires["beta"].calls))

    async def test_central_push_muted_target_and_device_revocation_no_network(self):
        from base64 import urlsafe_b64encode
        from unittest.mock import patch
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from codex_rc.central.notifications import Notice

        push = self.app.state.push
        alpha, beta = self.ids
        public = (
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        )
        encode = lambda b: urlsafe_b64encode(b).decode().rstrip("=")
        body = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/synthetic-fixture",
            "keys": {"p256dh": encode(public), "auth": encode(b"a" * 16)},
            "mutedThreads": [{"targetId": alpha, "threadId": T}],
        }
        self.assertEqual((await self.a.get("/api/v2/push")).json()["available"], True)
        self.assertEqual(
            (
                await self.a.post(
                    "/api/v2/push", json={**body, "endpoint": "https://example.invalid/synthetic"}
                )
            ).status_code,
            422,
        )
        saved = (await self.a.post("/api/v2/push", json=body)).json()
        self.assertEqual(saved["mutedThreads"], body["mutedThreads"])
        from codex_rc.central.notifications import CentralPush

        with self.runtime.registry.repo.db() as db:
            encrypted = db.execute("SELECT data FROM central_push_subscriptions").fetchone()[0]
            self.assertNotIn(body["endpoint"], encrypted)
            self.assertNotIn(body["keys"]["auth"], encrypted)
            self.assertNotIn(
                b"PRIVATE KEY", db.execute("SELECT ciphertext FROM central_push_key").fetchone()[0]
            )
        self.assertEqual(
            CentralPush(self.runtime, b"d" * 32, "mailto:fixture@example.invalid").public_key, push.public_key
        )

        self.assertEqual(
            (await self.b.post("/api/v2/push", json={**body, "mutedThreads": []})).status_code, 409
        )
        peer_body = {**body, "endpoint": body["endpoint"] + "-other", "mutedThreads": []}
        self.assertEqual((await self.b.post("/api/v2/push", json=peer_body)).status_code, 200)
        scopes = await push.scopes(self.identity)
        with patch("codex_rc.central.notifications.send_web_push", return_value=None) as send:
            await push.deliver(
                Notice(self.identity, alpha, scopes[alpha][1], scopes[alpha][2], "attention", T)
            )
            send.assert_not_called()
            await push.deliver(Notice(self.identity, beta, scopes[beta][1], scopes[beta][2], "attention", T))
            self.assertEqual(send.call_count, 1)
            self.assertEqual(send.call_args.args[-2].endpoint, body["endpoint"])
            self.assertEqual(send.call_args.args[-1], {"kind": "attention", "targetId": beta, "threadId": T})
            self.runtime.registry.repo.revoke(self.identity.user_id, self.identity.device_id)
            await push.deliver(Notice(self.identity, beta, scopes[beta][1], scopes[beta][2], "attention", T))
            self.assertEqual(send.call_count, 1)
        with self.runtime.registry.repo.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM central_push_subscriptions WHERE user_id=?",
                    (self.identity.user_id,),
                ).fetchone()[0],
                0,
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_push_subscriptions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_push_mutes").fetchone()[0], 0)

    async def test_history_search_account_and_explicit_scan_are_scoped(self):
        alpha, beta = self.ids
        one = f"/api/v2/targets/{alpha}"
        two = f"/api/v2/targets/{beta}"
        a = one + f"/threads/{T}"
        b = two + f"/threads/{T}"
        query = {"query": "alpha"}
        self.assertEqual((await self.b.post(a + "/history-search", json=query)).status_code, 404)
        found = (await self.a.post(a + "/history-search", json=query)).json()
        self.assertEqual(found["matches"][0]["excerpt"], "alpha")
        self.assertTrue(found["nextCursor"])
        self.assertEqual(
            (
                await self.a.post(b + "/history-search", json={**query, "cursor": found["nextCursor"]})
            ).status_code,
            409,
        )
        self.assertEqual(
            (
                await self.a.post(a + "/history-search", json={**query, "cursor": found["nextCursor"]})
            ).status_code,
            200,
        )
        self.assertFalse(any(m == "thread/resume" for m, _ in self.wires["alpha"].calls))
        preview = (await self.a.get(a + "/items/text", params={"turnId": "turn"})).json()
        self.assertEqual(preview["text"], "alpha")
        self.assertEqual((await self.a.get(one + "/account")).json()["type"], "chatgpt")
        self.assertEqual((await self.a.get(one + "/account/usage")).json()["summary"], {"tokens": 12})
        self.assertEqual((await self.b.get(one + "/account/usage")).status_code, 404)
        self.assertEqual((await self.a.get(a + "/settings")).json()["threadId"], T)
        self.assertEqual((await self.b.post(one + "/scan", json={})).status_code, 404)
        scan = (await self.a.post(one + "/scan", json={})).json()
        self.assertEqual(scan["targetId"], alpha)
        self.assertTrue(scan["total"])
        self.assertFalse(any(m == "thread/resume" for m, _ in self.wires["beta"].calls))

    async def test_revoke_before_control_delivery(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        body = {"connectionEpoch": epoch, "operationId": str(uuid4())}
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        wire.pause_catalog = asyncio.Event()
        observed = len(wire.calls)
        action = asyncio.create_task(
            self.a.post(
                base + "/messages",
                json={**body, "operationId": str(uuid4()), "text": "fixture", "expectedTurnId": None},
            )
        )
        async with asyncio.timeout(2):
            while len(wire.calls) == observed:
                await asyncio.sleep(0.01)
        with self.runtime.registry.repo.db() as db:
            approval = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (target,)).fetchone()[
                0
            ]
        self.runtime.registry.revoke(approval)
        wire.pause_catalog.set()
        self.assertEqual((await action).status_code, 404)
        self.assertFalse(any(m.startswith("turn/") for m, _ in wire.calls))

    async def test_ws_selected_transcript_sends_native_delta_before_completion(self):
        from codex_rc.domain import ThreadState

        manager = self.runtime.active[self.ids[0]].manager
        state = manager.states[T] = ThreadState(T, metadata(T, {"type": "active"}), attached=True)
        manager.verified.add(T)
        state.absorb_turn({"id": "live-turn", "status": "inProgress", "items": []})
        selection = {"target": self.ids[0], "epoch": manager.epoch, "threadId": T}

        def delta(text):
            manager.event(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": T, "turnId": "live-turn", "itemId": "live-reply", "delta": text},
                },
                manager.last_seq + 1,
            )

        delta("first line")
        # The app and all native connection tasks run on the same event loop.
        # No real network, credentials or shared daemon are used.
        for web, allowed in ((self.b, False), (self.a, True)):
            token = web.cookies.get(COOKIE)
            device = self.app.state.auth.identity(token).device_id
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            await incoming.put({"type": "websocket.connect"})
            scope = {
                "type": "websocket",
                "asgi": {"version": "3.0", "spec_version": "2.3"},
                "scheme": "wss",
                "path": "/api/v2/events",
                "raw_path": b"/api/v2/events",
                "query_string": b"",
                "root_path": "",
                "http_version": "1.1",
                "headers": [
                    (b"host", b"localhost:6201"),
                    (b"origin", self.origin.encode()),
                    (b"cookie", f"{COOKIE}={token}".encode()),
                ],
                "client": ("127.0.0.1", 12345),
                "server": ("localhost", 6201),
                "subprotocols": ["codex-rc-v2", "device." + device],
            }
            task = asyncio.create_task(self.app(scope, incoming.get, outgoing.put))
            try:

                async def next_event(kind):
                    async with asyncio.timeout(5):
                        while True:
                            message = await outgoing.get()
                            self.assertNotEqual(message["type"], "websocket.close")
                            if message["type"] == "websocket.send":
                                event = json.loads(message["text"])
                                if event["type"] == kind:
                                    return event

                self.assertEqual((await asyncio.wait_for(outgoing.get(), 3))["type"], "websocket.accept")
                await next_event("targets.changed")
                await incoming.put(
                    {
                        "type": "websocket.receive",
                        "text": json.dumps(
                            {"type": "transcript.subscribe", "subscription": 7, "scope": selection}
                        ),
                    }
                )
                snapshot = await next_event("transcript.live")
                self.assertTrue(snapshot["reset"])
                if not allowed:
                    self.assertEqual(snapshot["turns"], [])
                    continue
                self.assertEqual(snapshot["turns"][-1]["items"][-1]["text"], "first line")
                delta("\nsecond line")
                patch = await next_event("transcript.live")
                self.assertFalse(patch["reset"])
                self.assertEqual(patch["turns"][-1]["items"][-1]["delta"], "\nsecond line")
                self.assertNotIn("text", patch["turns"][-1]["items"][-1])
                self.assertEqual(patch["subscription"], 7)
            finally:
                await incoming.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(task, 5)

    async def test_ws_origin_and_owner_isolation(self):
        from contextlib import closing

        with closing(TestClient(self.app, base_url=self.origin)) as c:
            c.cookies.set(COOKIE, self.b.cookies.get(COOKIE))
            with (
                self.assertRaises(WebSocketDisconnect),
                c.websocket_connect(
                    "wss://localhost:6201/api/v2/events", headers={"Origin": "https://elsewhere.invalid"}
                ),
            ):
                pass
            with c.websocket_connect(
                "wss://localhost:6201/api/v2/events", headers={"Origin": self.origin}
            ) as ws:
                self.assertEqual(ws.receive_json(), {"type": "targets.changed", "targets": {}})
            with (
                self.assertRaises(WebSocketDisconnect),
                c.websocket_connect(
                    "wss://localhost:6201/api/v2/events",
                    headers={"Origin": self.origin},
                    subprotocols=["codex-rc-v2", "device.foreign"],
                ),
            ):
                pass
            c.cookies.set(COOKIE, self.a.cookies.get(COOKIE))
            with c.websocket_connect(
                "wss://localhost:6201/api/v2/events", headers={"Origin": self.origin}
            ) as ws:
                self.assertEqual(set(ws.receive_json()["targets"]), set(self.ids))
