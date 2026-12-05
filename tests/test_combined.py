"""Both production API adapters on one origin, using fixture identities only."""

import asyncio
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from codex_rc.central.auth import hash_password
from codex_rc.central.config import CentralConfig
from codex_rc.central.repository import CentralRepository
from codex_rc.combined import create_combined_app
from codex_rc.config import Config
from codex_rc.local_account import read_local_account, write_local_account
from codex_rc.central.web import COOKIE as CENTRAL_COOKIE
from codex_rc.web import COOKIE as LOCAL_COOKIE

ORIGIN = "https://localhost:7002"
HEADERS = {"Origin": ORIGIN}
LOCAL = "synthetic-local-combined-password"
CENTRAL = "synthetic-central-combined-password"
USERNAME = "fixture-admin"


class CombinedFixture(unittest.TestCase):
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
        self.local = Config(
            root / "missing.sock",
            "synthetic-local-token-for-fixtures",
            **common,
            auth_mode="password",
            session_db=root / "local.db",
            local_account=read_local_account(account),
            local_account_path=account,
        )
        self.central = CentralConfig(root / "central.db", b"f" * 32, **common)
        self.repository = CentralRepository(self.central.database)
        self.owner = self.repository.bootstrap_admin(USERNAME, hash_password(CENTRAL))["id"]

    def client(self, owner=None):
        app = create_combined_app(self.local, self.central, local_owner_id=owner)

        async def observed(scope, receive, send):
            if scope["type"] != "websocket":
                await app(scope, receive, send)
                return
            closed = scope["test.websocket_closed"] = asyncio.Event()
            try:
                await app(scope, receive, send)
            finally:
                closed.set()

        return self.enterContext(TestClient(observed, base_url=ORIGIN))

    @contextmanager
    def websocket(self, client, url, **kwargs):
        with client.websocket_connect(url, **kwargs) as stream:
            yield stream
            # Complete the normal ASGI disconnect before TestClient cancels its session task.
            stream.close()

            async def closed():
                async with asyncio.timeout(3):
                    await stream.scope["test.websocket_closed"].wait()

            stream.portal.call(closed)


class CombinedTests(CombinedFixture):
    def test_public_entry_points_and_scope_metadata(self):
        client = self.client()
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
        client = self.client()
        self.assertEqual(client.get("/api/state").status_code, 401)
        denied = client.get("/api/v2/targets")
        self.assertEqual((denied.status_code, denied.json()["code"]), (401, "AUTH_REQUIRED"))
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
        with self.websocket(client, central_ws, headers=HEADERS) as ws:
            self.assertEqual(ws.receive_json(), {"type": "targets.changed", "targets": {}})
        device = client.get("/api/v2/auth/session").json()["deviceId"]
        with self.websocket(
            client, central_ws, headers=dict(HEADERS), subprotocols=["codex-rc-v2", "device." + device]
        ) as stream:
            self.assertEqual(
                stream.receive_json(), {"schemaVersion": 2, "type": "targets.changed", "targets": {}}
            )
        login("v1", LOCAL)
        self.assertEqual(client.get("/api/state", headers={"X-RC-Device": "wrong"}).status_code, 401)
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

    def test_linked_account_uses_one_revocable_session_in_both_modes(self):
        client = self.client(self.owner)
        self.assertTrue(client.get("/api/deployment").json()["sharedLogin"])
        credentials = {"username": USERNAME, "password": CENTRAL, "remember": True}
        reply = client.post("/api/v2/auth/login", headers=HEADERS, json=credentials)
        self.assertEqual(reply.status_code, 200)
        self.assertIn(CENTRAL_COOKIE, client.cookies)
        self.assertNotIn(LOCAL_COOKIE, client.cookies)
        central = client.get("/api/v2/auth/session").json()
        self.assertTrue(central["canUseLocal"])
        local = client.get("/api/v1/auth/session").json()
        self.assertEqual(local["authMethod"], "central")
        self.assertEqual(local["deviceId"], "central:" + central["deviceId"])
        self.assertEqual(client.get("/api/v1/state").status_code, 200)
        self.assertEqual(
            client.get("/api/v1/state", headers={"X-RC-Device": "central:stale"}).status_code, 401
        )
        self.assertEqual(client.get("/api/v2/targets").status_code, 200)
        self.assertTrue(self.repository.active_device(self.owner, central["deviceId"]))
        with client.websocket_connect("wss://localhost:7002/api/v1/events", headers=HEADERS) as ws:
            self.assertEqual(ws.receive_json()["type"], "state.snapshot")
            self.assertEqual(client.post("/api/v2/auth/logout", headers=HEADERS).status_code, 200)
            with self.assertRaises(WebSocketDisconnect):
                ws.receive_json()
        self.assertFalse(self.repository.active_device(self.owner, central["deviceId"]))
        self.assertEqual(client.get("/api/v1/state").status_code, 401)
        reply = client.post("/api/v2/auth/login", headers=HEADERS, json=credentials)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(client.post("/api/v1/auth/logout", headers=HEADERS).status_code, 200)
        self.assertEqual(client.get("/api/v2/targets").status_code, 401)
        self.assertNotIn(CENTRAL_COOKIE, client.cookies)

    def test_late_scoped_logout_preserves_replacement_device_and_cookie(self):
        for linked, version, password in ((False, "v1", LOCAL), (True, "v1", CENTRAL), (True, "v2", CENTRAL)):
            with self.subTest(linked=linked, version=version):
                client = self.client(self.owner if linked else None)
                prefix = f"/api/{version}/auth"
                login = "/api/v2/auth/login" if linked else prefix + "/login"

                def signin():
                    reply = client.post(
                        login, headers=HEADERS, json={"username": USERNAME, "password": password}
                    )
                    self.assertEqual(reply.status_code, 200)
                    return client.get(prefix + "/session").json()["deviceId"]

                first, replacement = signin(), signin()
                self.assertNotEqual(first, replacement)
                stale = client.post(prefix + "/logout", headers={**HEADERS, "X-RC-Device": first})
                self.assertEqual(stale.status_code, 401)
                self.assertNotIn("set-cookie", stale.headers)
                self.assertEqual(client.get(prefix + "/session").json()["deviceId"], replacement)
                ended = client.post(prefix + "/logout", headers={**HEADERS, "X-RC-Device": replacement})
                self.assertEqual(ended.json(), {"authenticated": False})
                self.assertNotIn("set-cookie", ended.headers)
                self.assertFalse(client.get(prefix + "/session").json()["authenticated"])
                if linked:
                    self.assertFalse(client.get("/api/v1/auth/session").json()["authenticated"])
                    self.assertFalse(client.get("/api/v2/auth/session").json()["authenticated"])
                    explicit_local = client.post(
                        "/api/v1/auth/login", headers=HEADERS, json={"username": USERNAME, "password": LOCAL}
                    )
                    self.assertEqual(explicit_local.status_code, 200)
                    self.assertEqual(client.get("/api/v1/auth/session").json()["authMethod"], "password")

    def test_unlinked_central_admin_cannot_fall_back_to_a_legacy_cookie(self):
        with self.repository.db(write=True) as conn:
            self.repository.insert_user(conn, "other-admin", hash_password(CENTRAL), "admin")
        client = self.client(self.owner)
        local_login = client.post(
            "/api/v1/auth/login", headers=HEADERS, json={"username": USERNAME, "password": LOCAL}
        )
        self.assertEqual(local_login.status_code, 200)
        local_cookie = client.cookies.get(LOCAL_COOKIE)
        self.assertEqual(client.get("/api/v1/state").status_code, 200)
        result = client.post(
            "/api/v2/auth/login", headers=HEADERS, json={"username": "other-admin", "password": CENTRAL}
        )
        self.assertEqual(result.status_code, 200)
        self.assertNotIn(LOCAL_COOKIE, client.cookies)
        client.cookies.set(LOCAL_COOKIE, local_cookie)
        self.assertFalse(client.get("/api/v2/auth/session").json()["canUseLocal"])
        self.assertEqual(client.get("/api/v1/state").status_code, 401)
        with (
            self.assertRaises(WebSocketDisconnect),
            client.websocket_connect("wss://localhost:7002/api/v1/events", headers=HEADERS),
        ):
            pass

    def test_password_reset_and_unknown_link_cannot_authorize_local(self):
        with self.assertRaisesRegex(ValueError, "owner ID does not exist"):
            create_combined_app(self.local, self.central, local_owner_id=str(uuid4()))
        with self.repository.db(write=True) as conn:
            conn.execute("UPDATE users SET must_change_password=1 WHERE id=?", (self.owner,))
        client = self.client(self.owner)
        reply = client.post(
            "/api/v2/auth/login", headers=HEADERS, json={"username": USERNAME, "password": CENTRAL}
        )
        self.assertEqual(reply.status_code, 200)
        self.assertTrue(client.get("/api/v2/auth/session").json()["mustChangePassword"])
        self.assertFalse(client.get("/api/v1/auth/session").json()["authenticated"])
        self.assertEqual(client.get("/api/v1/state").status_code, 401)
        old_token = client.cookies.get(CENTRAL_COOKIE)
        response = client.post(
            "/api/v2/auth/password",
            headers=HEADERS,
            json={"currentPassword": CENTRAL, "newPassword": "synthetic-combined-replacement-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.get("/api/v1/state").status_code, 200)
        self.assertEqual(
            client.get("/api/v1/state", headers={"Cookie": f"{CENTRAL_COOKIE}={old_token}"}).status_code, 401
        )
