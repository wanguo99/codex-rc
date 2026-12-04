import asyncio
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from httpx import AsyncClient, ASGITransport
from codex_rc.auth import Auth, Identity
from codex_rc.config import Config
from codex_rc.lifecycle import Lifecycle
from codex_rc.sessions import SessionManager, ThreadState, Pending, Conflict
from codex_rc.web import create_app
from codex_rc.operations import Operations
from codex_rc.usage import Usage
from codex_rc.workspaces import Workspaces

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

    def test_command_epoch_guard_rejects_stale_and_rechecks_at_send(self):
        self.manager.send_message = AsyncMock(return_value={"accepted": True})
        self.manager.interrupt = AsyncMock()
        self.manager.answer = AsyncMock()
        self.manager.rpc = AsyncMock()
        path = "/api/v1/threads/fixture"
        for suffix, fields in (
            ("/messages", {"text": "fixture"}),
            ("/interrupt", {"expectedTurnId": "fixture-turn"}),
            ("/queue", {"text": "fixture", "expectedSnapshot": "a" * 32}),
            ("/interactions/fixture-request/responses", {"choice": "decline"}),
        ):
            response = self.owner.post(
                path + suffix,
                json=fields | {"connectionEpoch": "stale-epoch"},
                headers=HEADERS,
            )
            self.assertEqual(response.status_code, 409)
        self.manager.send_message.assert_not_awaited()
        self.manager.interrupt.assert_not_awaited()
        self.manager.answer.assert_not_awaited()
        self.manager.rpc.call.assert_not_awaited()

        async def change_epoch(*args, before_send, **kwargs):
            self.manager.epoch = "new-fixture-epoch"
            before_send()

        self.manager.send_message.side_effect = change_epoch
        response = self.owner.post(
            path + "/messages",
            json={"text": "fixture", "connectionEpoch": self.manager.epoch, "operationId": "guard-fixture"},
            headers=HEADERS,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.owner.get("/api/v1/operations/guard-fixture").json()["state"], "rejected")

    def test_settings_epoch_guard_rejects_stale_and_rechecks_at_send(self):
        path = "/api/v1/threads/fixture/settings"
        for method, fields in (
            ("change", {"model": "fixture-model"}),
            ("change_profile", {"permissions": "fixture-profile"}),
        ):
            with patch.object(Usage, method, new_callable=AsyncMock) as mutate:
                stale = self.owner.patch(
                    path, json=fields | {"connectionEpoch": "stale-epoch"}, headers=HEADERS
                )
                self.assertEqual(stale.status_code, 409)
                mutate.assert_not_awaited()

                async def changed(*args, before_send, **kwargs):
                    self.manager.epoch = "next-fixture-epoch-" + method
                    before_send()

                mutate.side_effect = changed
                operation_id = "fixture-guard-" + method
                result = self.owner.patch(
                    path,
                    json=fields | {"connectionEpoch": self.manager.epoch, "operationId": operation_id},
                    headers=HEADERS,
                )
                self.assertEqual(result.status_code, 409)
                mutate.assert_awaited_once()
                self.assertEqual(
                    self.owner.get("/api/v1/operations/" + operation_id).json()["state"], "rejected"
                )

    def test_lifecycle_epoch_guard_rejects_stale_and_rechecks_at_send(self):
        self.manager.connected = self.manager.synchronized = True
        path = "/api/v1/threads/fixture"
        for method, url, fields, domain, action in (
            ("POST", "/api/v1/threads", {"workspaceId": "fixture-project"}, Workspaces, "start"),
            ("POST", path + "/resume", {}, SessionManager, "resume_saved"),
            ("PATCH", path, {"name": "fixture"}, Lifecycle, "change"),
            ("POST", path + "/archive", {}, Lifecycle, "change"),
            ("POST", path + "/unarchive", {"archived": True}, Lifecycle, "change"),
            ("DELETE", path, {"confirmId": "fixture"}, Lifecycle, "change"),
        ):
            with (
                self.subTest(method=method, url=url),
                patch.object(domain, action, new_callable=AsyncMock) as mutate,
            ):
                stale = self.owner.request(
                    method, url, json=fields | {"connectionEpoch": "stale-epoch"}, headers=HEADERS
                )
                self.assertEqual(stale.status_code, 409)
                mutate.assert_not_awaited()

                async def changed(*args, before_send, **kwargs):
                    self.manager.epoch += "-next"
                    before_send()

                mutate.side_effect = changed
                operation_id = "fixture-guard-" + method + "-" + url.rsplit("/", 1)[1]
                result = self.owner.request(
                    method,
                    url,
                    json=fields | {"operationId": operation_id, "connectionEpoch": self.manager.epoch},
                    headers=HEADERS,
                )
                self.assertEqual(result.status_code, 409)
                mutate.assert_awaited_once()
                self.assertEqual(
                    self.owner.get("/api/v1/operations/" + operation_id).json()["state"], "rejected"
                )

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
            {
                "command": "x" * (256 * 1024 + 1),
                "cwd": "/workspace/test",
                "availableDecisions": ["accept", "decline"],
            },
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

    def test_local_operation_state_and_audit_commit_together(self):
        import sqlite3

        identity = Identity("fixture-device", "owner")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.db"
            auth = Auth(SECRET, path)
            operations = Operations(auth)
            op, _ = operations.begin(identity, "fixture-request", "answer:thread:opaque", {})
            with auth.db() as db:
                db.execute("""CREATE TRIGGER fixture_failure BEFORE INSERT ON audit WHEN NEW.outcome='confirmed'
                           BEGIN SELECT RAISE(ABORT,'fixture'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                operations.confirmed_interaction(op)
            self.assertEqual(operations.get(identity, op)["state"], "submitting")
            with auth.db() as db:
                db.execute("DROP TRIGGER fixture_failure")
            operations.confirmed_interaction(op)
            operations.update(op, "awaiting_confirmation")
            operations.disconnected()
            operations.confirmed_interaction(op)
            with auth.db() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT device,action,outcome FROM audit WHERE object=? ORDER BY id", (op,)
                    ).fetchall(),
                    [
                        (identity.device_id, "answer", "submitting"),
                        (identity.device_id, "answer", "confirmed"),
                    ],
                )
            auth.close()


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

        async def blocked(*_, archived=False):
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


class LocalAccountTests(unittest.TestCase):
    def test_account_mode_migration_credentials_and_remembered_login(self):
        from codex_rc.local_account import read_local_account, write_local_account

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "sessions.db"
            old = Auth(SECRET, path)
            old_cookie = old.login(SECRET, remember=True)
            username = "fixture-admin"
            password = "synthetic-fixture-pass"
            write_local_account(root / "local-account.json", username, password)
            account = read_local_account(root / "local-account.json")
            self.assertEqual(account.username, username)
            self.assertNotIn(password, (root / "local-account.json").read_text())
            config = Config(
                Path("/unused"),
                SECRET,
                frozenset({ORIGIN}),
                Path("/unused"),
                Path("/unused"),
                Path("/unused"),
                session_db=path,
                auth_mode="password",
                local_account=account,
            )
            app = create_app(config, autostart=False)
            with TestClient(app, base_url=ORIGIN) as web:
                unauthenticated = web.get("/api/v1/auth/session").json()
                self.assertEqual(unauthenticated["authMode"], "password")
                self.assertNotIn("username", unauthenticated)
                # Existing token and missing/wrong usernames cannot enter account mode.
                for body in (
                    {"password": SECRET},
                    {"password": password},
                    {"username": username, "password": SECRET},
                    {"username": "other-fixture", "password": password},
                ):
                    response = web.post("/api/v1/auth/login", headers=HEADERS, json=body)
                    self.assertEqual(response.status_code, 401)
                body = {"username": username, "password": password, "remember": True}
                reply = web.post("/api/v1/auth/login", headers=HEADERS, json=body)
                self.assertEqual(web.get("/api/v1/auth/session").json()["username"], username)
                self.assertEqual(reply.status_code, 200)
                cookie = reply.cookies.get("codex_rc_session")
                self.assertIsNotNone(cookie)
                self.assertIn("Max-Age=2592000", reply.headers["set-cookie"])
                self.assertEqual(web.get("/api/v1/auth/session").json()["authMethod"], "password")
                self.assertEqual(
                    web.post(
                        "/api/v1/devices/pairings", headers=HEADERS, json={"role": "read", "label": "fixture"}
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    web.post("/api/v1/auth/pair", headers=HEADERS, json={"code": "fixture"}).status_code, 403
                )
            reopened = Auth(SECRET, path, mode="password", account=account)
            self.assertFalse(reopened.valid(old_cookie))
            self.assertTrue(reopened.valid(cookie))
            write_local_account(root / "local-account.json", username, "synthetic-new-fixture-pass")
            changed = Auth(
                SECRET, path, mode="password", account=read_local_account(root / "local-account.json")
            )
            self.assertFalse(changed.valid(cookie))

    def test_private_account_file_rejects_unsafe_modes(self):
        from codex_rc.local_account import read_local_account, write_local_account

        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "local-account.json"
            write_local_account(file, "fixture-admin", "fixture-admin")
            file.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "private"):
                read_local_account(file)

    def test_default_password_is_lan_only_and_forces_password_change(self):
        from codex_rc.local_account import read_local_account, write_local_account
        from dataclasses import replace

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            account_path = root / "local-account.json"
            write_local_account(account_path, "admin", "admin", initial=True)
            lan = "192.168.50.10"
            origin = f"https://{lan}:6201"
            config = Config(
                Path("/unused"),
                SECRET,
                frozenset({origin, ORIGIN}),
                Path("/unused"),
                Path("/unused"),
                Path("/unused"),
                session_db=root / "state.db",
                auth_mode="password",
                local_account=read_local_account(account_path),
                local_account_path=account_path,
                lan_host=lan,
            )
            app = create_app(config, autostart=False)
            body = {"username": "admin", "password": "admin", "remember": True}
            with TestClient(app, base_url=ORIGIN) as proxy:
                # A spoofed HTTP Host/Origin cannot change the underlying listener.
                self.assertEqual(
                    proxy.post(
                        "/api/v1/auth/login", json=body, headers={"Origin": origin, "Host": lan + ":6201"}
                    ).status_code,
                    403,
                )
            with TestClient(app, base_url=origin) as web:
                headers = {"Origin": origin}
                self.assertEqual(web.post("/api/v1/auth/login", json=body, headers=headers).status_code, 200)
                initial_cookie = web.cookies.get("codex_rc_session")
                session = web.get("/api/v1/auth/session").json()
                self.assertTrue(session["mustChangePassword"])
                self.assertEqual(session["permissions"], [])
                self.assertEqual(web.get("/api/v1/state").status_code, 403)
                with (
                    self.assertRaises(WebSocketDisconnect),
                    web.websocket_connect(
                        origin.replace("https:", "wss:") + "/api/v1/events", headers=headers
                    ),
                ):
                    pass
                replacement = "synthetic-renewed-password"
                change = {"currentPassword": "wrong", "newPassword": replacement, "remember": True}
                self.assertEqual(
                    web.post("/api/v1/auth/password", json=change, headers=headers).status_code, 403
                )
                changed = web.post(
                    "/api/v1/auth/password", json={**change, "currentPassword": "admin"}, headers=headers
                )
                self.assertEqual(changed.status_code, 200, changed.text)
                self.assertFalse(web.get("/api/v1/auth/session").json()["mustChangePassword"])
                self.assertEqual(web.get("/api/v1/state").status_code, 200)
                new_cookie = web.cookies.get("codex_rc_session")
                self.assertNotEqual(initial_cookie, new_cookie)
            self.assertFalse(read_local_account(account_path).must_change_password)
            restarted = create_app(
                replace(config, local_account=read_local_account(account_path)), autostart=False
            )
            with TestClient(restarted, base_url=ORIGIN) as web:
                self.assertEqual(web.post("/api/v1/auth/login", json=body, headers=HEADERS).status_code, 401)
                web.cookies.set("codex_rc_session", initial_cookie)
                self.assertEqual(web.get("/api/v1/state").status_code, 401)
                web.cookies.set("codex_rc_session", new_cookie)
                self.assertEqual(web.get("/api/v1/state").status_code, 200)
                self.assertEqual(
                    web.post(
                        "/api/v1/auth/password",
                        headers=HEADERS,
                        json={
                            "currentPassword": replacement,
                            "newPassword": "synthetic-second-password",
                            "remember": True,
                        },
                    ).status_code,
                    200,
                )
