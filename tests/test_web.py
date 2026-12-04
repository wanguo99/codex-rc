import gzip
import unittest
import tempfile
import stat
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from codex_rc.config import Config
from codex_rc.sessions import SessionManager, ThreadState
from codex_rc.web import create_app
from codex_rc.auth import Auth, REMEMBER_SECONDS
from codex_rc.static_assets import accepted_encodings

ORIGIN = "https://localhost:6201"
PASSWORD = "test-config-only-password-not-real"


class WebTests(unittest.TestCase):
    def test_prompt_library_owner_persistence_and_conflict(self):
        self.assertEqual(self.client.get("/api/v1/prompts").status_code, 401)
        self.login()
        path = "/api/v1/prompts"
        self.assertEqual(self.client.get(path).json(), {"revision": 0, "items": []})
        saved = self.client.put(
            path, json={"revision": 0, "items": ["  Synthetic prompt  "]}, headers={"Origin": ORIGIN}
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json(), {"revision": 1, "items": ["Synthetic prompt"]})
        stale = self.client.put(path, json={"revision": 0, "items": []}, headers={"Origin": ORIGIN})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "HTTP_409")
        self.assertEqual(self.client.get(path).json(), saved.json())
        self.client.post("/api/v1/auth/logout", json={}, headers={"Origin": ORIGIN})
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.get(path).json(), saved.json())
        pairing = self.client.post(
            "/api/v1/devices/pairings",
            json={"role": "message", "label": "fixture"},
            headers={"Origin": ORIGIN},
        ).json()
        paired = TestClient(self.client.app, base_url=ORIGIN)
        self.addCleanup(paired.close)
        self.assertEqual(
            paired.post(
                "/api/v1/auth/pair",
                json={"code": pairing["code"], "remember": False},
                headers={"Origin": ORIGIN},
            ).status_code,
            200,
        )
        self.assertEqual(paired.get(path).status_code, 403)
        self.assertEqual(
            paired.put(path, json={"revision": 1, "items": []}, headers={"Origin": ORIGIN}).status_code, 403
        )

    def test_all_v1_success_and_error_responses_are_documented(self):
        config = Config(
            Path("/unused"), PASSWORD, frozenset({ORIGIN}), Path("/unused"), Path("/unused"), Path("/unused")
        )
        app = create_app(config, autostart=False)
        self.addCleanup(app.state.auth.close)
        schema = app.openapi()
        for path, methods in schema["paths"].items():
            if not path.startswith("/api/v1/"):
                continue
            for method, operation in methods.items():
                with self.subTest(path=path, method=method):
                    self.assertTrue(operation["responses"]["200"]["content"]["application/json"]["schema"])
                    self.assertEqual(
                        operation["responses"]["403"]["content"]["application/json"]["schema"],
                        {"$ref": "#/components/schemas/ErrorResponse"},
                    )

    def test_static_encoding_preferences_respect_quality(self):
        self.assertEqual(accepted_encodings("gzip;q=0.8, br;q=0.4"), ["gzip", "br"])
        self.assertEqual(accepted_encodings("br;q=0, *;q=0.5"), ["gzip"])
        self.assertEqual(accepted_encodings("gzip;q=invalid, identity"), [])

    def test_public_fingerprints_negotiate_compression_without_caching_private_api(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "assets"
            assets.mkdir()
            name = "index-Abcd1234.js"
            raw = b"// synthetic static asset\n" * 100
            (assets / name).write_bytes(raw)
            (assets / (name + ".gz")).write_bytes(gzip.compress(raw))
            config = Config(
                Path("/unused"), PASSWORD, frozenset({ORIGIN}), Path("/unused"), Path("/unused"), root
            )
            app = create_app(config, autostart=False)
            with TestClient(app, base_url=ORIGIN) as client:
                compressed = client.get("/assets/" + name, headers={"Accept-Encoding": "gzip"})
                self.assertEqual(compressed.status_code, 200)
                self.assertEqual(compressed.headers["content-encoding"], "gzip")
                self.assertEqual(compressed.content, raw)
                self.assertIn("javascript", compressed.headers["content-type"])
                self.assertIn("immutable", compressed.headers["cache-control"])
                self.assertEqual(compressed.headers["vary"], "Accept-Encoding")
                identity = client.get("/assets/" + name, headers={"Accept-Encoding": "br;q=0, gzip;q=0"})
                self.assertNotIn("content-encoding", identity.headers)
                self.assertEqual(identity.content, raw)
                self.assertEqual(client.get("/api/session").headers["cache-control"], "no-store")

    def setUp(self):
        config = Config(
            Path("/unused"),
            PASSWORD,
            frozenset({ORIGIN}),
            Path("/unused"),
            Path("/unused"),
            Path("frontend/dist"),
            frozenset({"test"}),
        )
        manager = SessionManager(config.socket, config.allowlist)
        manager.states["test"] = ThreadState(
            "test", {"id": "test", "status": {"type": "idle"}, "updatedAt": 1, "canAcceptDirectInput": True}
        )
        self.manager = manager
        app = create_app(config, manager, autostart=False)
        self.addCleanup(app.state.auth.close)
        self.client = TestClient(app, base_url=ORIGIN)

    def tearDown(self):
        self.client.close()

    def login(self):
        return self.client.post("/api/login", json={"password": PASSWORD}, headers={"Origin": ORIGIN})

    def test_simulated_lifecycle_contract_confirms_identity_and_never_replays(self):
        # All operations below use the fake RPC and synthetic thread ID.
        self.login()
        self.manager.connected = self.manager.synchronized = True
        self.manager.rpc = AsyncMock()
        status = "active"
        native_writes = []

        async def call(method, params):
            meta = {"id": "test", "source": "cli", "status": {"type": status}}
            if method == "thread/list":
                return {"data": [] if params.get("ancestorThreadId") else [meta]}
            if method == "thread/read":
                return {"thread": meta}
            if method == "thread/loaded/list":
                return {"data": []}
            if method == "thread/delete":
                native_writes.append(params)
            return {}

        self.manager.rpc.call.side_effect = call
        path = "/api/v1/threads/test"
        headers = {"Origin": ORIGIN}

        def delete(body):
            return self.client.request("DELETE", path, json=body, headers=headers)

        self.assertEqual(delete({"operationId": "no-confirm"}).status_code, 422)
        rejected = delete({"operationId": "active-delete", "confirmId": "test"})
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(set(rejected.json()), {"detail", "code", "requestId"})
        self.assertEqual(self.client.get("/api/v1/operations/active-delete").json()["state"], "rejected")
        self.assertEqual(native_writes, [])
        status = "idle"
        payload = {"operationId": "confirmed-delete", "confirmId": "test"}
        confirmed = delete(payload)
        self.assertEqual(confirmed.status_code, 200)
        self.assertTrue(confirmed.json()["accepted"])
        self.assertEqual(confirmed.json()["state"], "confirmed")
        self.assertEqual(confirmed.json()["operationId"], payload["operationId"])
        self.assertEqual(delete(payload).json()["state"], "confirmed")
        self.assertEqual(native_writes, [{"threadId": "test"}])

    def test_extension_read_scope_and_advanced_write_gate(self):
        path = "/api/v1/threads/test/history-search"
        self.assertEqual(
            self.client.post(path, json={"query": "fixture"}, headers={"Origin": ORIGIN}).status_code, 401
        )
        self.login()
        self.manager.connected = self.manager.synchronized = True
        self.manager.rpc = AsyncMock()
        self.manager.rpc.call.return_value = {
            "data": [
                {"turnId": "turn", "item": {"id": "msg", "type": "agentMessage", "text": "Fixture reply"}}
            ],
            "nextCursor": None,
        }
        self.assertEqual(self.client.post(path, json={"query": "fixture"}).status_code, 403)
        response = self.client.post(path, json={"query": "fixture"}, headers={"Origin": ORIGIN})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["matches"][0]["itemId"], "msg")
        self.assertEqual(
            self.client.post(
                "/api/v1/threads/outside/history-search",
                json={"query": "fixture"},
                headers={"Origin": ORIGIN},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                path, json={"query": "fixture", "cursor": "invalid"}, headers={"Origin": ORIGIN}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/threads/test/fork", json={"turnId": "turn"}, headers={"Origin": ORIGIN}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post("/api/v1/threads/test/compact", json={}, headers={"Origin": ORIGIN}).status_code,
            409,
        )
        self.manager.rpc.call.assert_awaited_once()
        capabilities = self.client.get("/api/v1/capabilities").json()
        self.assertEqual(capabilities["advancedLifecycle"], {"fork": False, "compact": False})

    def test_access_requires_login_and_origin(self):
        self.assertEqual(self.client.get("/api/state").status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"password": PASSWORD}).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/login", json={"password": PASSWORD}, headers={"Origin": "https://other.example"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/login", json={"password": "wrong"}, headers={"Origin": ORIGIN}
            ).status_code,
            401,
        )
        response = self.login()
        self.assertEqual(response.status_code, 200)
        cookie = response.headers["set-cookie"].lower()
        for attribute in ("secure", "httponly", "samesite=strict"):
            self.assertIn(attribute, cookie)
        self.assertEqual(self.client.get("/api/state").status_code, 200)
        self.assertEqual(self.client.get("/api/threads/other").status_code, 404)
        self.assertEqual(self.client.get("/api/threads/test").status_code, 200)
        self.assertEqual(
            self.client.post("/api/logout", json={}, headers={"Origin": ORIGIN}).status_code, 200
        )
        self.assertEqual(self.client.get("/api/state").status_code, 401)

    def test_websocket_requires_auth_and_origin(self):
        self.login()
        with self.client.websocket_connect(
            "wss://localhost:6201/api/events", headers={"Origin": ORIGIN}
        ) as ws:
            self.assertEqual(ws.receive_json()["type"], "changed")

    def test_v1_snapshot_and_delta(self):
        self.login()

        async def scan():
            self.manager.states["test"].metadata["name"] = "Renamed fixture"
            self.manager.changed()
            return {"total": 1, "added": 0, "removed": 0, "unreadable": 0}

        self.manager.scan = scan
        with self.client.websocket_connect(
            "wss://localhost:6201/api/v1/events", headers={"Origin": ORIGIN}
        ) as ws:
            initial = ws.receive_json()
            self.assertEqual(initial["type"], "state.snapshot")
            self.client.post("/api/scan", json={}, headers={"Origin": ORIGIN}).raise_for_status()
            event = ws.receive_json()
            self.assertEqual(event["type"], "state.delta")
            self.assertEqual(event["baseRevision"], initial["revision"])
            self.assertEqual(event["data"]["threads"][0]["title"], "Renamed fixture")

    def test_scan_requires_login_and_trusted_origin(self):
        self.manager.scan = AsyncMock(return_value={"total": 1, "added": 0, "removed": 0, "unreadable": 0})
        self.assertEqual(self.client.post("/api/scan", json={}, headers={"Origin": ORIGIN}).status_code, 401)
        self.login()
        self.assertEqual(
            self.client.post("/api/scan", json={}, headers={"Origin": "https://other.example"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/scan", json={}, headers={"Origin": ORIGIN}).json()["total"], 1
        )
        self.manager.scan.assert_awaited_once()

    def test_remember_cookie(self):
        self.assertNotIn("max-age", self.login().headers["set-cookie"].lower())
        response = self.client.post(
            "/api/login", json={"password": PASSWORD, "remember": True}, headers={"Origin": ORIGIN}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"Max-Age={REMEMBER_SECONDS}", response.headers["set-cookie"])

    def test_history_and_quick_requests_are_scoped_and_authenticated(self):
        self.manager.history = AsyncMock(return_value={"turns": [], "nextCursor": None})
        self.assertEqual(self.client.get("/api/threads/test/requests").status_code, 401)
        self.assertEqual(self.client.get("/api/threads/test/history").status_code, 401)
        self.login()
        self.assertEqual(self.client.get("/api/threads/other/requests").status_code, 404)
        self.assertEqual(self.client.get("/api/threads/other/history").status_code, 404)
        self.assertEqual(
            self.client.get("/api/threads/test/requests").json(), {"pending": [], "needsAttention": False}
        )
        self.assertEqual(
            self.client.get("/api/threads/test/history?cursor=fixture").json(),
            {"turns": [], "nextCursor": None},
        )
        self.manager.history.assert_awaited_once_with("test", "fixture")

    def test_pending_file_context_recovered_by_scoped_quick_read(self):
        self.login()
        s = self.manager.states["test"]
        s.attached = True
        self.manager.connected = True
        self.manager.rpc = AsyncMock()
        self.manager.rpc.call.return_value = {
            "data": [
                {
                    "turnId": "turn",
                    "item": {
                        "id": "item",
                        "type": "fileChange",
                        "changes": [{"path": "example.txt", "kind": {"type": "add"}, "diff": "+fixture"}],
                    },
                }
            ]
        }
        s.apply(
            {
                "id": 42,
                "method": "item/fileChange/requestApproval",
                "params": {
                    "threadId": "test",
                    "turnId": "turn",
                    "itemId": "item",
                },
            }
        )
        self.assertTrue(s.public_pending()[0]["contextIncomplete"])
        response = self.client.get("/api/v1/threads/test/interactions")
        self.assertEqual(response.status_code, 200)
        pending = response.json()["pending"][0]
        self.assertIn("accept", pending["options"])
        self.assertIn("+fixture", pending["diff"])
        self.assertEqual(pending["fileChanges"], "新增 example.txt")
        self.manager.rpc.call.assert_awaited_once_with(
            "thread/items/read",
            {
                "threadId": "test",
                "turnId": "turn",
                "itemIds": ["item"],
            },
            timeout=2,
        )
        self.assertEqual(self.client.get("/api/v1/threads/test?view=messages").json()["pending"][0], pending)
        self.manager.rpc.respond.assert_not_called()

    def test_cold_catalog_and_transcript_without_resume(self):
        self.manager.states.clear()
        self.manager.connected = self.manager.synchronized = True
        self.manager.rpc = AsyncMock()
        meta = {
            "id": "test",
            "name": "Saved fixture",
            "source": "cli",
            "cwd": "/fixture",
            "status": {"type": "notLoaded"},
            "recencyAt": 100,
            "canAcceptDirectInput": False,
        }

        async def rpc(method, params):
            if method == "thread/list":
                self.assertTrue(params["currentAccountOnly"])
                self.assertFalse(params["archived"])
                return {"data": [meta]}
            if method == "thread/items/list":
                self.assertEqual(params["threadId"], "test")
                return {
                    "data": [
                        {
                            "turnId": "turn",
                            "item": {"id": "message", "type": "agentMessage", "text": "Stored reply"},
                        }
                    ]
                }
            raise AssertionError(method)

        self.manager.rpc.call.side_effect = rpc
        path = "/api/v1/threads/test"
        self.assertEqual(self.client.get("/api/v1/threads?kind=catalog").status_code, 401)
        self.assertEqual(self.client.get(path + "/transcript").status_code, 401)
        self.login()
        catalog = self.client.get("/api/v1/threads?kind=catalog").json()
        self.assertEqual(catalog["threads"][0]["status"], "notLoaded")
        detail = self.client.get(path).json()
        self.assertEqual(detail["turns"], [])
        self.assertFalse(detail["canSend"])
        response = self.client.get(path + "/transcript?view=messages")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["turns"][0]["items"][0]["text"], "Stored reply")
        self.assertEqual(self.client.get("/api/v1/threads/outside/transcript").status_code, 404)
        self.assertEqual(
            self.client.post(
                path + "/messages", json={"text": "Must not send"}, headers={"Origin": ORIGIN}
            ).status_code,
            404,
        )
        self.assertEqual(self.manager.states, {})
        self.manager.rpc.request.assert_not_awaited()

    def test_message_time_requires_auth_scope_and_returns_only_time(self):
        self.manager.last_message_time = AsyncMock(return_value={"lastMessageAt": 123.456})
        path = "/api/v1/threads/test/message-time"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.login()
        self.assertEqual(self.client.get("/api/v1/threads/other/message-time").status_code, 404)
        self.assertEqual(self.client.get(path + "?archived=true").json(), {"lastMessageAt": 123.456})
        self.manager.last_message_time.assert_awaited_once_with("test", archived=True)

    def test_transcript_pages_require_scope_and_limit(self):
        self.manager.transcript = AsyncMock(return_value={"turns": [], "nextCursor": "next"})
        path = "/api/v1/threads/test/transcript"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.login()
        self.assertEqual(self.client.get("/api/v1/threads/other/transcript").status_code, 404)
        self.assertEqual(self.client.get(path + "?limit=51").status_code, 422)
        self.assertEqual(self.client.get(path + "?limit=0").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/threads/test?itemLimit=51").status_code, 422)
        self.assertEqual(
            self.client.get(path + "?cursor=fixture&limit=30").json(), {"turns": [], "nextCursor": "next"}
        )
        self.manager.transcript.assert_awaited_once_with("test", "fixture", 30, "all", archived=False)
        self.assertEqual(self.client.get(path + "?view=messages&archived=true").status_code, 200)
        self.manager.transcript.assert_awaited_with("test", None, 30, "messages", archived=True)

    def test_blank_thread_history_and_read_error_contract(self):
        from codex_rc.rpc import RpcError

        self.login()
        self.manager.connected = self.manager.synchronized = True
        self.manager.rpc = AsyncMock()
        self.manager.rpc.call.side_effect = [
            RpcError(-32601, "RPC error", reason="items_list_unavailable"),
            RpcError(-32600, "RPC error", reason="history_not_materialized"),
        ]
        response = self.client.get("/api/v1/threads/test/transcript?view=messages")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"turns": [], "nextCursor": None})
        self.manager.rpc.call.side_effect = RpcError(-32600, "private fixture error")
        response = self.client.get("/api/v1/threads/test/transcript?view=messages")
        self.assertEqual(response.status_code, 409)
        self.assertIn("读取会话信息", response.json()["detail"])
        self.assertNotIn("private fixture", response.text)

    def test_lazy_activity_and_message_view_require_auth_and_scope(self):
        self.manager.turn_activity = AsyncMock(return_value={"items": [], "nextCursor": None})
        self.manager.transcript = AsyncMock(return_value={"turns": [], "nextCursor": None})
        path = "/api/v1/threads/test/turns/fixture/activity"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.login()
        self.assertEqual(self.client.get("/api/v1/threads/other/turns/fixture/activity").status_code, 404)
        self.assertEqual(self.client.get(path + "?limit=51").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/threads/test/transcript?view=unknown").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/threads/test/transcript?view=messages").status_code, 200)
        self.manager.transcript.assert_awaited_once_with("test", None, 30, "messages", archived=False)
        self.manager.turn_activity.assert_not_awaited()
        self.assertEqual(self.client.get(path).status_code, 200)
        self.manager.turn_activity.assert_awaited_once_with("test", "fixture", None, 30, archived=False)
        self.assertEqual(self.client.get(path + "?archived=true").status_code, 200)
        self.manager.turn_activity.assert_awaited_with("test", "fixture", None, 30, archived=True)
        self.manager.item_content = AsyncMock(
            return_value={"text": "fixture", "nextOffset": None, "totalLength": 7}
        )
        item_path = "/api/v1/threads/test/items/fixture?turnId=turn&archived=true"
        self.assertEqual(self.client.get(item_path).status_code, 200)
        self.manager.item_content.assert_awaited_once_with(
            "test", "turn", "fixture", "text", 0, archived=True
        )

    def test_saved_list_and_resume_are_authenticated(self):
        self.manager.saved_threads = AsyncMock(return_value={"threads": [], "nextCursor": None})
        self.manager.resume_saved = AsyncMock(return_value={"thread": {"id": "test"}})
        self.assertEqual(self.client.get("/api/saved-threads").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/saved-threads/test/resume", json={}, headers={"Origin": ORIGIN}
            ).status_code,
            401,
        )
        self.login()
        self.assertEqual(self.client.get("/api/saved-threads?search=abc&cursor=page").status_code, 200)
        self.manager.saved_threads.assert_awaited_once_with("page", "abc")
        self.assertEqual(
            self.client.post(
                "/api/saved-threads/test/resume", json={}, headers={"Origin": "https://other.example"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/saved-threads/test/resume", json={}, headers={"Origin": ORIGIN}).json()[
                "thread"
            ]["id"],
            "test",
        )
        self.manager.resume_saved.assert_awaited_once_with("test")
        self.manager.resume_saved.side_effect = KeyError("other")
        self.assertEqual(
            self.client.post(
                "/api/saved-threads/other/resume", json={}, headers={"Origin": ORIGIN}
            ).status_code,
            404,
        )


class PersistentAuthTests(unittest.TestCase):
    def test_remember_capacity_preserves_existing_logins(self):
        with tempfile.TemporaryDirectory() as directory:
            auth = Auth(PASSWORD, Path(directory) / "sessions.db")
            tokens = [auth.login(PASSWORD, True) for _ in range(64)]
            from fastapi import HTTPException

            with self.assertRaises(HTTPException) as rejected:
                auth.login(PASSWORD, True)
            self.assertEqual(rejected.exception.status_code, 429)
            self.assertTrue(all(auth.valid(token) for token in tokens))
            auth.logout(tokens[0])
            self.assertTrue(auth.valid(auth.login(PASSWORD, True)))

    def test_remember_restart_logout_and_key_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.sqlite3"
            auth = Auth(PASSWORD, path)
            remembered = auth.login(PASSWORD, True)
            temporary = auth.login(PASSWORD, False)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with closing(sqlite3.connect(path)) as db:
                digest, expires = db.execute("SELECT digest,expires FROM remembered").fetchone()
            self.assertNotEqual(digest, remembered)
            self.assertEqual(len(digest), 64)
            restarted = Auth(PASSWORD, path)
            self.assertTrue(restarted.valid(remembered))
            self.assertFalse(restarted.valid(temporary))
            self.assertFalse(Auth(PASSWORD + "rotated", path).valid(remembered))
            restarted.logout(remembered)
            self.assertFalse(Auth(PASSWORD, path).valid(remembered))
