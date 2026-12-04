"""Exercise Central Local enrollment through an owned, synthetic Unix App Server."""

import asyncio
import hashlib
import hmac
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time
import unittest
from uuid import uuid4

import httpx
from websockets.asyncio.server import unix_serve

from codex_rc.auth import Auth
from codex_rc.central.config import CentralConfig, LocalTargetConfig
from codex_rc.central.repository import CentralRepository
from codex_rc.central.web import COOKIE, create_central_app
from codex_rc.preferences import Preferences
from test_central_catalog import FakeWire, T

ORIGIN = "https://localhost:7002"


class PreviousCentralRepository(CentralRepository):
    def migrate(self):
        with self.db(write=True) as db:
            self.upgrade(db, 17)


class LocalTargetTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        database = root / "central.sqlite3"
        legacy = root / "local.sqlite3"
        socket = root / "fixture.sock"
        repo = PreviousCentralRepository(database)
        self.repo = repo
        self.admin = repo.bootstrap_admin("fixture-platform-admin", "hash")
        self.owner = repo.create_user("fixture-local-owner", "hash")
        self.app = create_central_app(
            CentralConfig(
                database,
                b"l" * 32,
                frozenset({ORIGIN}),
                root,
                root,
                root,
                local_target=LocalTargetConfig(self.owner["id"], socket, legacy_db=self.seed_auth(legacy)),
            )
        )
        self.runtime = self.app.state.connections
        with repo.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 19)
        self.wires = []
        server = await unix_serve(self.handle, path=str(socket))
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.addAsyncCleanup(self.runtime.close)
        self.a, device = self.client(self.owner)
        self.b, _ = self.client(self.admin)
        self.legacy_id = str(uuid4())
        with self.legacy_auth.db() as db:
            db.execute(
                "INSERT INTO operations(id,device,fingerprint,state,updated) VALUES (?,?,?,'unknown',?)",
                (self.legacy_id, "central:" + device, "synthetic-fingerprint", time()),
            )
        self.legacy_before = hashlib.sha256(legacy.read_bytes()).hexdigest()
        self.legacy = legacy

    def seed_auth(self, path):
        self.legacy_auth = Auth("synthetic-fixture-secret", path)
        self.addCleanup(self.legacy_auth.close)
        prefs = Preferences(self.legacy_auth, None, None)
        with self.legacy_auth.db() as db:
            scope = hmac.digest(prefs.scope_key, b"synthetic-native-user:fixture-account", "sha256").hex()
            db.execute("INSERT INTO preferences VALUES (?,?,?)", (scope, 2, '{"pins":["' + T + '"]}'))
        return path

    def client(self, user):
        token = str(uuid4())
        auth = self.app.state.auth
        device = self.repo.issue(user["id"], "hash", auth.digest(token), time() + 600)
        client = httpx.AsyncClient(
            base_url=ORIGIN,
            headers={"Origin": ORIGIN, "X-RC-Device": device},
            cookies={COOKIE: token},
            transport=httpx.ASGITransport(app=self.app),
        )
        self.addAsyncCleanup(client.aclose)
        return client, device

    async def handle(self, connection):
        wire = FakeWire("Local fixture")
        self.wires.append(wire)

        async def replies():
            async for message in wire:
                await connection.send(message)

        producer = asyncio.create_task(replies())
        try:
            async for message in connection:
                await wire.send(message)
        finally:
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)

    async def connected(self):
        body = {"operationId": str(uuid4())}
        response = await self.a.post("/api/v2/local-target/connect", json=body)
        self.assertEqual(response.status_code, 202, response.text)
        ident = response.json()["id"]
        self.assertEqual(response.json()["kind"], "local")
        self.assertEqual((await self.a.post("/api/v2/local-target/connect", json=body)).json()["id"], ident)
        async with asyncio.timeout(3):
            while not self.runtime.active[ident].online:
                await asyncio.sleep(0.01)
        return ident

    async def test_local_access_and_migration_keep_central_scope(self):
        self.assertTrue((await self.a.get("/api/v2/enrollment-policy")).json()["localAvailable"])
        self.assertFalse((await self.b.get("/api/v2/enrollment-policy")).json()["localAvailable"])
        self.assertFalse(self.wires)
        connect = "/api/v2/local-target/connect"
        command = {"operationId": str(uuid4())}
        self.assertEqual((await self.b.post(connect, json=command)).status_code, 404)
        self.assertEqual(
            (await self.a.post(connect, json={**command, "socket": "/fixture/elsewhere"})).status_code, 422
        )
        self.assertFalse(self.wires)
        target = await self.connected()
        base = f"/api/v2/targets/{target}"
        self.assertEqual(len(self.wires), 1)
        response = await self.a.get(base + "/threads")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["threads"][0]["id"], T)
        self.assertEqual((await self.a.get("/api/v2/threads")).json()["items"][0]["targetId"], target)
        self.assertEqual((await self.b.get(base + "/threads")).status_code, 404)
        self.assertEqual((await self.a.get(base + "/credentials")).status_code, 404)
        preferences = await self.a.get(base + "/preferences")
        self.assertEqual(preferences.status_code, 200, preferences.text)
        self.assertEqual(preferences.json()["data"]["pins"], [T])
        self.assertEqual(preferences.json()["revision"], 2)
        legacy = "/api/v2/local-target/legacy-operations"
        self.assertEqual((await self.b.get(legacy)).status_code, 404)
        self.assertEqual((await self.a.get(legacy)).json()["items"][0]["operationId"], self.legacy_id)
        self.assertEqual(
            (await self.a.post(f"{legacy}/{self.legacy_id}/review", json={"confirmed": True})).status_code,
            200,
        )
        self.assertEqual((await self.a.get(legacy)).json()["items"], [])
        self.assertEqual(hashlib.sha256(self.legacy.read_bytes()).hexdigest(), self.legacy_before)
        self.assertEqual((await self.a.post("/api/v2/local-target/disconnect", json={})).status_code, 200)
        self.assertEqual((await self.a.get(base)).json()["connectionState"], "offline")
        self.assertEqual(await self.connected(), target)
        self.assertEqual(len(self.wires), 2)
        self.assertEqual((await self.a.delete(base)).status_code, 200)
        self.assertEqual((await self.a.get(base + "/threads")).status_code, 404)
        self.assertEqual((await self.a.get("/api/v2/health/ready")).status_code, 200)
        self.assertFalse(any(method.startswith("turn/") for wire in self.wires for method, _ in wire.calls))

    async def test_two_devices_receive_one_native_request_and_send_one_response(self):
        target = await self.connected()
        wire = self.wires[0]
        manager = self.runtime.active[target].manager
        async with asyncio.timeout(3):
            while T not in manager.states or not manager.states[T].attached:
                await asyncio.sleep(0.01)
        await wire.q.put(
            json.dumps(
                {
                    "id": 42,
                    "method": "item/commandExecution/requestApproval",
                    "params": {"threadId": T, "command": "fixture", "availableDecisions": ["decline"]},
                }
            )
        )
        async with asyncio.timeout(3):
            while not manager.states[T].pending:
                await asyncio.sleep(0.01)
        other_device, _ = self.client(self.owner)
        root = f"/api/v2/targets/{target}/threads/{T}/interactions"
        key = (await self.a.get(root)).json()["pending"][0]["key"]
        self.assertEqual((await other_device.get(root)).json()["pending"][0]["key"], key)
        denial = {"connectionEpoch": manager.epoch, "operationId": str(uuid4()), "choice": "decline"}
        reply = root + "/" + key + "/responses"
        self.assertEqual((await self.a.post(reply, json=denial)).status_code, 409)
        self.assertFalse(wire.responses)
        old = "/api/v2/local-target/legacy-operations/" + self.legacy_id + "/review"
        self.assertEqual((await self.a.post(old, json={"confirmed": True})).status_code, 200)
        self.assertEqual(
            (await self.a.post(reply, json={**denial, "operationId": self.legacy_id})).status_code, 409
        )
        self.assertEqual((await self.a.post(reply, json=denial)).json()["state"], "awaiting_confirmation")
        results = await asyncio.gather(self.a.post(reply, json=denial), other_device.post(reply, json=denial))
        self.assertTrue(all(response.status_code == 200 for response in results))
        self.assertEqual(wire.responses, [{"id": 42, "result": {"decision": "decline"}}])
        await wire.q.put(
            json.dumps({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}})
        )
        async with asyncio.timeout(2):
            while manager.states[T].pending:
                await asyncio.sleep(0.01)
        self.assertEqual((await other_device.get(root)).json()["pending"], [])
        self.runtime.active[target].touched = monotonic() - 901
        await asyncio.sleep(1.1)
        self.assertTrue(self.runtime.active[target].online)
