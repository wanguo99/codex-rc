import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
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
        )
        self.manager = SessionManager(config.socket, config.allowlist)
        self.manager.states["fixture"] = ThreadState("fixture", {"id": "fixture", "status": {"type": "idle"}})
        self.app = create_app(config, self.manager, autostart=False)
        self.owner = TestClient(self.app, base_url=ORIGIN)
        self.owner.post("/api/login", json={"password": SECRET}, headers=HEADERS).raise_for_status()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.owner.close)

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
