"""Both production API adapters on one origin, using fixture identities only."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from codex_rc.central.auth import hash_password
from codex_rc.central.config import CentralConfig
from codex_rc.central.repository import CentralRepository
from codex_rc.combined import create_combined_app
from codex_rc.config import Config
from codex_rc.local_account import read_local_account, write_local_account

ORIGIN = "https://localhost:7002"
HEADERS = {"Origin": ORIGIN}
LOCAL = "synthetic-local-combined-password"
CENTRAL = "synthetic-central-combined-password"
USERNAME = "fixture-admin"


class CombinedTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        account = root / "local-account.json"
        write_local_account(account, USERNAME, LOCAL)
        (root / "index.html").write_text("<html>fixture shell</html>")
        (root / "sw.js").write_text("// fixture worker")
        (root / "manifest.webmanifest").write_text('{"name":"Codex RC","id":"/","start_url":"/","scope":"/"}')
        common = dict(
            origins=frozenset({ORIGIN}),
            tls_cert=root / "cert",
            tls_key=root / "key",
            frontend=root,
            port=7002,
        )
        local = Config(
            root / "missing.sock",
            "synthetic-local-token-for-fixtures",
            **common,
            auth_mode="password",
            session_db=root / "local.db",
            local_account=read_local_account(account),
            local_account_path=account,
        )
        central = CentralConfig(root / "central.db", b"f" * 32, **common)
        CentralRepository(central.database).bootstrap_admin(USERNAME, hash_password(CENTRAL))
        self.client = self.enterContext(TestClient(create_combined_app(local, central), base_url=ORIGIN))

    def test_public_entry_points_and_scope_metadata(self):
        client = self.client
        self.assertEqual(client.get("/api/deployment").json()["modes"], ["local", "central"])
        self.assertEqual(client.get("/api/v2/deployment").json()["apiVersion"], 2)
        self.assertEqual(client.get("/api/health").json()["status"], "ok")
        self.assertEqual(client.get("/api/v2/health/ready").status_code, 200)
        self.assertEqual(client.get("/central/").text, client.get("/").text)
        self.assertEqual(client.get("/central/sw.js").text, client.get("/sw.js").text)
        self.assertEqual(client.get("/manifest.webmanifest").json()["start_url"], "/?mode=local")
        central_manifest = client.get("/central/manifest.webmanifest").json()
        self.assertEqual(central_manifest["scope"], "/central/")
        self.assertEqual(central_manifest["start_url"], "/central/")
        self.assertEqual(client.get("/central/api/v2/targets").status_code, 404)
        self.assertEqual(client.get("/", headers={"Host": "untrusted.invalid"}).status_code, 400)

    def test_same_origin_authentication_and_websockets_are_independent(self):
        client = self.client
        self.assertEqual(client.get("/api/state").status_code, 401)
        self.assertEqual(client.get("/api/v2/targets").status_code, 401)
        for version, password in (("v1", CENTRAL), ("v2", LOCAL)):
            reply = client.post(
                f"/api/{version}/auth/login",
                headers=HEADERS,
                json={"username": USERNAME, "password": password},
            )
            self.assertEqual(reply.status_code, 401)

        def login(version, password):
            reply = client.post(
                f"/api/{version}/auth/login",
                headers=HEADERS,
                json={"username": USERNAME, "password": password},
            )
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertIn("HttpOnly", reply.headers["set-cookie"])
            self.assertIn("Secure", reply.headers["set-cookie"])

        local_ws = "wss://localhost:7002/api/v1/events"
        central_ws = "wss://localhost:7002/api/v2/events"
        login("v2", CENTRAL)
        self.assertEqual(client.get("/api/v2/targets").json(), {"items": []})
        self.assertEqual(client.get("/api/state").status_code, 401)
        with self.assertRaises(WebSocketDisconnect), client.websocket_connect(local_ws, headers=HEADERS):
            pass
        with client.websocket_connect(central_ws, headers=HEADERS) as ws:
            self.assertEqual(ws.receive_json(), {"type": "targets.changed", "targets": {}})
        login("v1", LOCAL)
        self.assertEqual(client.get("/api/state").status_code, 200)
        with client.websocket_connect(local_ws, headers=HEADERS) as ws:
            self.assertEqual(ws.receive_json()["type"], "state.snapshot")
        self.assertEqual(
            client.post("/api/v2/auth/logout", headers={"Origin": "https://untrusted.invalid"}).status_code,
            403,
        )
        self.assertEqual(client.post("/api/v2/auth/logout", headers=HEADERS).status_code, 200)
        self.assertEqual(client.get("/api/state").status_code, 200)
        self.assertEqual(client.get("/api/v2/targets").status_code, 401)
        with self.assertRaises(WebSocketDisconnect), client.websocket_connect(central_ws, headers=HEADERS):
            pass
