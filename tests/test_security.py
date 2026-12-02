import asyncio
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from httpx import AsyncClient, ASGITransport
from codex_rc.auth import Auth
from codex_rc.config import Config
from codex_rc.sessions import SessionManager, ThreadState, Pending, Conflict
from codex_rc.web import create_app
from codex_rc.operations import Operations

ORIGIN = "https://localhost:6201"
SECRET = "synthetic-password-only-not-real"
HEADERS = {"Origin": ORIGIN}


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        config = Config(
            Path("/unused"),
            SECRET,
            frozenset({ORIGIN}),
            Path("/unused"),
            Path("/unused"),
            Path("/unused"),
            frozenset({"fixture"}),
            session_db=Path(self.tmp.name) / "state.db",
            hsts_seconds=31536000,
        )
        self.manager = SessionManager(config.socket, config.allowlist)
        self.manager.states["fixture"] = ThreadState("fixture", {"id": "fixture", "status": {"type": "idle"}})
        self.app = create_app(config, self.manager, autostart=False)
        self.owner = TestClient(self.app, base_url=ORIGIN)
        self.owner.post("/api/login", json={"password": SECRET}, headers=HEADERS).raise_for_status()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.owner.close)

    def test_security_headers_on_early_rejection_and_normal_response(self):
        rejected = self.owner.post("/api/logout", json={})
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.json()["code"], "HTTP_403")
        for response in (rejected, self.owner.get("/api/session")):
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(response.headers["x-frame-options"], "DENY")
            self.assertEqual(response.headers["strict-transport-security"], "max-age=31536000")
            self.assertIn("camera=()", response.headers["permissions-policy"])

    def test_websocket_per_device_limit_releases_on_disconnect(self):
        with ExitStack() as stack:
            for _ in range(4):
                ws = stack.enter_context(
                    self.owner.websocket_connect("wss://localhost:6201/api/v1/events", headers=HEADERS)
                )
                self.assertEqual(ws.receive_json()["type"], "state.snapshot")
            with self.assertRaises(WebSocketDisconnect) as rejected:
                with self.owner.websocket_connect("wss://localhost:6201/api/v1/events", headers=HEADERS):
                    pass
            self.assertEqual(rejected.exception.code, 1013)
        with self.owner.websocket_connect("wss://localhost:6201/api/v1/events", headers=HEADERS) as ws:
            self.assertEqual(ws.receive_json()["type"], "state.snapshot")

    def test_pairing_one_use_read_only_revocation(self):
        code = self.owner.post(
            "/api/v1/devices/pairings", json={"role": "read", "label": "fixture"}, headers=HEADERS
        ).json()["code"]
        with TestClient(self.app, base_url=ORIGIN) as other:
            self.assertEqual(
                other.post("/api/v1/auth/pair", json={"code": code}, headers=HEADERS).status_code, 200
            )
            self.assertEqual(
                other.post("/api/v1/auth/pair", json={"code": code}, headers=HEADERS).status_code, 401
            )
            ident = other.get("/api/session").json()["deviceId"]
            self.assertEqual(other.get("/api/state").status_code, 200)
            self.assertEqual(
                other.post(
                    "/api/threads/fixture/message", json={"text": "fixture"}, headers=HEADERS
                ).status_code,
                403,
            )
            self.assertEqual(
                other.post("/api/saved-threads/fixture/resume", json={}, headers=HEADERS).status_code, 403
            )
            self.assertEqual(other.get("/api/v1/devices").status_code, 403)
            self.assertEqual(self.owner.delete("/api/v1/devices/" + ident).status_code, 403)
            self.assertEqual(self.owner.delete("/api/v1/devices/" + ident, headers=HEADERS).status_code, 200)
            self.assertEqual(other.get("/api/state").status_code, 401)

    def test_idempotent_message(self):
        self.manager.send_message = AsyncMock(return_value={"accepted": True})
        body = {"text": "fixture", "operationId": "operation-fixture"}
        url = "/api/v1/threads/fixture/messages"
        self.assertEqual(self.owner.post(url, json=body, headers=HEADERS).json()["state"], "confirmed")
        self.assertEqual(self.owner.post(url, json=body, headers=HEADERS).json()["state"], "confirmed")
        self.assertEqual(
            self.owner.post(url, json=body | {"text": "different"}, headers=HEADERS).status_code, 409
        )
        self.manager.send_message.assert_awaited_once()
        self.assertEqual(self.owner.get("/api/v1/operations/operation-fixture").json()["state"], "confirmed")

    def test_unknown_operation_never_replayed(self):
        self.manager.send_message = AsyncMock(side_effect=TimeoutError())
        body = {"text": "fixture", "operationId": "uncertain-fixture"}
        url = "/api/v1/threads/fixture/messages"
        self.assertEqual(self.owner.post(url, json=body, headers=HEADERS).status_code, 503)
        self.assertEqual(self.owner.post(url, json=body, headers=HEADERS).status_code, 409)
        self.manager.send_message.assert_awaited_once()
        self.assertEqual(self.owner.get("/api/v1/operations/uncertain-fixture").json()["state"], "unknown")

    def test_delete_requires_explicit_confirmation(self):
        response = self.owner.request(
            "DELETE",
            "/api/v1/threads/fixture",
            json={"confirmId": "wrong", "operationId": "fixture-delete"},
            headers=HEADERS,
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("fixture", self.manager.states)

    def test_readiness(self):
        self.assertEqual(self.owner.get("/api/v1/health/live").status_code, 200)
        self.assertEqual(self.owner.get("/api/v1/health/ready").status_code, 503)
        self.manager.connected = self.manager.synchronized = True
        self.assertEqual(self.owner.get("/api/v1/health/ready").status_code, 200)


class SafetyStateTests(unittest.TestCase):
    def test_incomplete_approval_denies_allow(self):
        p = Pending(
            "fixture",
            1,
            "item/commandExecution/requestApproval",
            {"command": "x" * 6001, "cwd": "/workspace/test", "availableDecisions": ["accept", "decline"]},
        )
        self.assertTrue(p.public()["contextIncomplete"])
        self.assertEqual(p.public()["options"], ["decline"])
        with self.assertRaises(Conflict):
            p.response("accept", None)

    def test_account_change_invalidates_state(self):
        m = SessionManager(Path("/unused"))
        m.states["fixture"] = ThreadState("fixture", {"id": "fixture", "status": {"type": "idle"}})
        epoch = m.epoch
        m.event({"method": "account/updated", "params": {}}, 1)
        self.assertNotEqual(epoch, m.epoch)
        self.assertEqual(m.state()["threads"], [])

    def test_operation_restart_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.db"
            auth = Auth(SECRET, path)
            identity = auth.identity(auth.login(SECRET, True))
            store = Operations(auth)
            store.begin(identity, "fixture-op", "message", {"text": "fixture"})
            again = Operations(Auth(SECRET, path))
            self.assertEqual(again.get(identity, "fixture-op")["state"], "unknown")


class HistoryLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_expensive_reads_have_device_budget_and_release(self):
        config = Config(
            Path("/unused"),
            SECRET,
            frozenset({ORIGIN}),
            Path("/unused"),
            Path("/unused"),
            Path("/unused"),
            frozenset({"fixture"}),
        )
        manager = SessionManager(config.socket, config.allowlist)
        manager.states["fixture"] = ThreadState("fixture", {"id": "fixture", "status": {"type": "idle"}})
        app = create_app(config, manager, autostart=False)
        self.addCleanup(app.state.auth.close)
        released = asyncio.Event()
        full = asyncio.Event()
        calls = 0

        async def blocked(*_):
            nonlocal calls
            calls += 1
            if calls == 2:
                full.set()
            await released.wait()
            return {"turns": [], "nextCursor": None}

        manager.transcript = blocked
        async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client:
            (await client.post("/api/login", json={"password": SECRET}, headers=HEADERS)).raise_for_status()
            path = "/api/v1/threads/fixture/transcript"
            tasks = [asyncio.create_task(client.get(path)) for _ in range(2)]
            try:
                await asyncio.wait_for(full.wait(), 3)
                self.assertEqual((await client.get(path)).status_code, 429)
                self.assertEqual(calls, 2)
            finally:
                released.set()
                results = await asyncio.gather(*tasks)
            self.assertEqual([r.status_code for r in results], [200, 200])
            self.assertEqual((await client.get(path)).status_code, 200)
