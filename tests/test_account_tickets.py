from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from time import time
from unittest.mock import patch

from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from browser_client import BrowserClient as TestClient

from codex_rc.server.web import create_app

COOKIE = "__Host-rc-login-7002"
from codex_rc.passwords import needs_upgrade
from web_account_fixture import WebAccountFixture, HEADERS, ORIGIN, USERNAME, FIXTURE_PASSWORD

TICKETS = "/api/v2/admin/account-tickets"
USE = "/api/v2/auth/account-tickets/consume"
LOGIN = "/api/v2/auth/login"
NEW = "synthetic-invite-user-password"
REGISTER = "/api/v2/auth/register"
RECOVERY_SETTINGS = "/api/v2/auth/recovery-settings"
RECOVER = "/api/v2/auth/recover"
QUESTION = {"question": "imaginary-place", "answer": "synthetic memorable answer for testing"}


class AccountTicketTests(WebAccountFixture):
    def setUp(self):
        super().setUp()
        self.app = create_app(self.config)
        self.admin = self.enterContext(TestClient(self.app, base_url=ORIGIN))
        self.login(self.admin, USERNAME, FIXTURE_PASSWORD)
        self.browser = self.enterContext(TestClient(self.app, base_url=ORIGIN))

    def test_public_login_routes(self):
        for path in ("/login", "/central/login"):
            response = self.browser.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.text, "<html>fixture shell</html>")

    def login(self, client, name, password, remember=True):
        response = client.post(
            LOGIN, headers=HEADERS, json=dict(username=name, password=password, remember=remember)
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def issue(self, kind="invite", name="fixture-invited"):
        response = self.admin.post(TICKETS, headers=HEADERS, json={"username": name, "purpose": kind})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    @staticmethod
    def body(ticket, password=NEW):
        return {k: ticket[k] for k in ("username", "purpose", "code")} | {"password": password}

    def test_concurrent_invitation_creates_one_empty_workspace_and_recovery_revokes_delivery(self):
        ticket = self.issue()
        self.assertNotIn(ticket["code"], self.admin.get(TICKETS).text)
        body = self.body(ticket)
        self.assertEqual(
            self.browser.post(USE, headers=HEADERS, json=body | {"purpose": "recovery"}).status_code, 403
        )
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(
                pool.map(lambda _: self.browser.post(USE, headers=HEADERS, json=body).status_code, range(2))
            )
        self.assertEqual(sorted(outcomes), [200, 403])
        self.login(self.browser, ticket["username"], NEW)
        session = self.browser.get("/api/v2/auth/session").json()
        self.assertNotIn("canUseLocal", session)
        self.assertEqual(self.browser.get("/api/v2/targets").json()["items"], [])
        self.assertEqual(self.browser.get(TICKETS).status_code, 403)
        with self.repository.db(write=True) as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM workspaces WHERE owner_id=?", (session["user"]["id"],)
                ).fetchone()[0],
                1,
            )
            db.execute(
                "INSERT INTO central_push_subscriptions VALUES(?,?,?,?)",
                (session["deviceId"], session["user"]["id"], "fixture-endpoint", "fixture-encrypted"),
            )
        recovery = self.issue("recovery", ticket["username"])
        self.assertEqual(self.browser.post(USE, headers=HEADERS, json=self.body(recovery)).status_code, 422)
        reset = self.browser.post(USE, headers=HEADERS, json=self.body(recovery, NEW + "2"))
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertEqual(self.browser.get("/api/v2/targets").status_code, 401)
        with self.repository.db() as db:
            self.assertFalse(db.execute("SELECT 1 FROM central_push_subscriptions").fetchone())
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM audit WHERE action LIKE 'account.%.consume'").fetchone()[0],
                2,
            )
        self.assertEqual(
            self.browser.post(USE, headers=HEADERS, json=self.body(recovery, NEW + "3")).status_code, 403
        )
        self.login(self.browser, ticket["username"], NEW + "2")
        self.assertTrue(self.admin.get("/api/v2/auth/session").json()["authenticated"])

    def test_open_invitation_unique_unreserved_name_and_single_use(self):
        path = "/api/v2/admin/open-invitations"
        first = self.admin.post(path, headers=HEADERS, json={"expiresInSeconds": 3600})
        second = self.admin.post(path, headers=HEADERS, json={})
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 201, second.text)
        one, two = first.json(), second.json()
        self.assertNotEqual(one["id"], two["id"])
        self.assertNotIn("username", one)
        self.assertNotIn(one["code"], self.admin.get(path).text)
        self.assertEqual(len(self.admin.get(path).json()["items"]), 2)
        reserved = self.issue(name="fixture-reserved")
        self.assertEqual({t["id"] for t in self.admin.get(TICKETS).json()["items"]}, {reserved["id"]})
        base = {"purpose": "invite", "code": one["code"], "password": NEW}
        for name in (USERNAME, reserved["username"]):
            self.assertEqual(
                self.browser.post(USE, headers=HEADERS, json=base | {"username": name}).status_code, 409
            )
        self.assertEqual(
            self.browser.post(
                USE, headers=HEADERS, json=base | {"username": "fixture-open-a", "platformRole": "admin"}
            ).status_code,
            422,
        )
        names = ["fixture-open-a", "fixture-open-b"]
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(
                pool.map(
                    lambda name: (
                        self.browser.post(USE, headers=HEADERS, json=base | {"username": name}).status_code
                    ),
                    names,
                )
            )
        self.assertEqual(sorted(outcomes), [200, 403])
        winner = names[outcomes.index(200)]
        self.login(self.browser, winner, NEW)
        self.assertEqual(self.browser.get("/api/v2/auth/session").json()["user"]["platformRole"], "user")
        self.assertEqual(self.browser.get("/api/v2/targets").json()["items"], [])
        self.assertEqual(self.browser.get(path).status_code, 403)
        self.assertEqual(self.browser.post(path, headers=HEADERS, json={}).status_code, 403)
        self.assertEqual(self.admin.delete(TICKETS + "/" + two["id"], headers=HEADERS).status_code, 200)
        self.assertEqual(
            self.browser.post(
                USE, headers=HEADERS, json=base | {"code": two["code"], "username": "fixture-revoked-name"}
            ).status_code,
            403,
        )
        expired = self.admin.post(path, headers=HEADERS, json={}).json()
        with self.repository.db(write=True) as db:
            db.execute("UPDATE account_tickets SET expires=? WHERE id=?", (time() - 1, expired["id"]))
        self.assertEqual(
            self.browser.post(
                USE,
                headers=HEADERS,
                json=base | {"code": expired["code"], "username": "fixture-expired-name"},
            ).status_code,
            403,
        )
        self.assertEqual(self.admin.get(path).json()["items"], [])

    def test_expiry_revocation_and_occupied_name(self):
        for outcome in ("revoke", "expire", "occupied"):
            name = "fixture-" + outcome
            ticket = self.issue(name=name)
            if outcome == "revoke":
                self.assertEqual(
                    self.admin.delete(TICKETS + "/" + ticket["id"], headers=HEADERS).status_code, 200
                )
            elif outcome == "expire":
                with self.repository.db(write=True) as db:
                    db.execute("UPDATE account_tickets SET expires=1")
            else:
                self.assertEqual(
                    self.admin.post(
                        "/api/v2/admin/users", headers=HEADERS, json={"username": name, "password": NEW}
                    ).status_code,
                    201,
                )
            self.assertEqual(self.browser.post(USE, headers=HEADERS, json=self.body(ticket)).status_code, 403)
        self.assertEqual(
            self.admin.post(
                TICKETS, headers=HEADERS, json={"username": USERNAME, "purpose": "recovery"}
            ).status_code,
            409,
        )

    def test_invitation_duration_bounds_and_public_recovery_unchanged(self):
        for index, duration in enumerate((300, 3600, 30 * 86400)):
            started = time()
            response = self.admin.post(
                TICKETS,
                headers=HEADERS,
                json={
                    "username": f"fixture-duration-{index}",
                    "purpose": "invite",
                    "expiresInSeconds": duration,
                },
            )
            self.assertEqual(response.status_code, 201, response.text)
            ticket = response.json()
            self.assertGreaterEqual(ticket["expiresAt"], started + duration)
            self.assertLessEqual(ticket["expiresAt"], time() + duration)
            with self.repository.db() as db:
                self.assertEqual(
                    db.execute("SELECT expires FROM account_tickets WHERE id=?", (ticket["id"],)).fetchone()[
                        0
                    ],
                    ticket["expiresAt"],
                )
        for duration in (0, 299, 30 * 86400 + 1, True, "3600", 300.5):
            self.assertEqual(
                self.admin.post(
                    TICKETS,
                    headers=HEADERS,
                    json={
                        "username": "fixture-invalid-duration",
                        "purpose": "invite",
                        "expiresInSeconds": duration,
                    },
                ).status_code,
                422,
            )
        self.assertEqual(
            self.admin.post(
                TICKETS,
                headers=HEADERS,
                json={
                    "username": "fixture-recovery",
                    "purpose": "recovery",
                    "expiresInSeconds": 3600,
                },
            ).status_code,
            422,
        )
        self.assertEqual(
            self.admin.post(
                TICKETS,
                headers=HEADERS,
                json={
                    "username": "fixture-no-admin-invite",
                    "purpose": "invite",
                    "platformRole": "admin",
                },
            ).status_code,
            422,
        )
        default = self.issue(name="fixture-default-duration")
        self.assertAlmostEqual(default["expiresAt"] - time(), 86400, delta=3)
        expired = self.issue(name="fixture-expired-duration")
        with self.repository.db(write=True) as db:
            db.execute("UPDATE account_tickets SET expires=? WHERE id=?", (time() - 1, expired["id"]))
        self.assertEqual(self.browser.post(USE, headers=HEADERS, json=self.body(expired)).status_code, 403)

    def test_login_policy_old_hash_and_activity(self):
        name = "fixture-legacy"
        encoded = Argon2id(
            salt=os.urandom(16), length=32, iterations=1, lanes=1, memory_cost=8192
        ).derive_phc_encoded(NEW.encode())
        self.repository.create_user(name, encoded)
        app = create_app(replace(self.config, remember_days=0, initial_password_policy="random"))
        with TestClient(app, base_url=ORIGIN) as client:
            self.assertEqual(client.get("/api/v2/auth/session").json()["rememberDays"], 0)
            cookie = self.login(client, name, NEW).headers["set-cookie"]
            self.assertNotIn("Max-Age", cookie)
            self.assertFalse(needs_upgrade(self.repository.login_record(name)["password_hash"]))
            device = client.get("/api/v2/auth/session").json()["deviceId"]
            with self.repository.db(write=True) as db:
                db.execute("UPDATE devices SET last_seen=1 WHERE id=?", (device,))
                expiry = db.execute(
                    "SELECT expires_at FROM web_sessions WHERE device_id=?", (device,)
                ).fetchone()[0]
                self.assertLessEqual(expiry - time(), 8 * 3600)
            self.assertEqual(client.get("/api/v2/auth/session").json()["deviceId"], device)
            with self.repository.db() as db:
                last_seen = db.execute("SELECT last_seen FROM devices WHERE id=?", (device,)).fetchone()[0]
                self.assertGreater(last_seen, time() - 20)
            self.assertEqual(client.post("/api/v2/auth/logout", headers=HEADERS).status_code, 200)
            self.login(client, USERNAME, FIXTURE_PASSWORD)
            self.assertEqual(
                client.post(
                    "/api/v2/admin/users",
                    json={"username": "fixture-random", "password": NEW},
                    headers=HEADERS,
                ).status_code,
                422,
            )
            result = client.post(
                "/api/v2/admin/users/generated",
                json={"username": "fixture-random", "platformRole": "admin"},
                headers=HEADERS,
            )
            self.assertEqual(result.status_code, 201, result.text)
            self.assertEqual(result.json()["user"]["platformRole"], "admin")
            self.assertEqual(client.post("/api/v2/auth/logout", headers=HEADERS).status_code, 200)
            self.login(client, "fixture-random", result.json()["initialPassword"])
            self.assertTrue(client.get("/api/v2/auth/session").json()["mustChangePassword"])
            self.assertTrue(client.cookies.get(COOKIE))

    def test_open_signup_reserves_invites_and_creates_an_isolated_user(self):
        data = {"username": "fixture-public", "password": NEW}
        self.assertNotIn("publicRegistration", self.browser.get("/api/v2/auth/session").json())
        self.assertEqual(self.browser.post(REGISTER, headers=HEADERS, json=data).status_code, 404)
        app = create_app(replace(self.config, public_registration=True))
        client = self.enterContext(TestClient(app, base_url=ORIGIN))
        self.assertTrue(client.get("/api/v2/auth/session").json()["publicRegistration"])
        self.assertEqual(client.post(REGISTER, json=data).status_code, 403)
        self.assertEqual(
            client.post(REGISTER, headers=HEADERS, json=data | {"platformRole": "admin"}).status_code, 422
        )
        ticket = self.issue()
        blocked = client.post(REGISTER, headers=HEADERS, json=data | {"username": ticket["username"]})
        self.assertEqual(blocked.status_code, 409)
        response = client.post(REGISTER, headers=HEADERS, json=data)
        self.assertEqual(response.status_code, 201, response.text)
        code = response.json()["code"]
        self.assertGreaterEqual(len(code), 32)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertIsNone(client.cookies.get(COOKIE))
        self.login(client, data["username"], NEW)
        session = client.get("/api/v2/auth/session").json()
        self.assertEqual(session["user"]["platformRole"], "user")
        self.assertFalse(session["mustChangePassword"])
        self.assertNotIn("canUseLocal", session)
        self.assertEqual(client.get("/api/v2/targets").json()["items"], [])
        self.assertEqual(client.get("/api/v2/admin/users").status_code, 403)
        self.assertNotIn(code, client.get(RECOVERY_SETTINGS).text)
        self.assertEqual(client.get(RECOVERY_SETTINGS).json()["method"], "code")
        reset = client.post(RECOVER, headers=HEADERS, json=data | {"password": NEW + "2", "code": code})
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertEqual(client.get("/api/v2/targets").status_code, 401)
        self.assertEqual(
            client.post(
                RECOVER, headers=HEADERS, json=data | {"password": NEW + "3", "code": code}
            ).status_code,
            403,
        )

    def test_recovery_question_is_scoped_and_can_require_both_credentials(self):
        ticket = self.issue()
        self.assertEqual(self.browser.post(USE, headers=HEADERS, json=self.body(ticket)).status_code, 200)
        self.login(self.browser, ticket["username"], NEW)
        data = {"username": ticket["username"], "password": NEW + "2"}
        self.assertEqual(
            self.admin.post(
                RECOVERY_SETTINGS, headers=HEADERS, json={"method": "question", **QUESTION}
            ).status_code,
            422,
        )
        issued = self.browser.post(RECOVERY_SETTINGS, headers=HEADERS, json={"method": "both", **QUESTION})
        self.assertEqual(issued.status_code, 200, issued.text)
        code = issued.json()["code"]
        with self.repository.db() as db:
            stored = db.execute("SELECT code_digest,answer_hash FROM account_recovery").fetchone()
            self.assertNotEqual(stored[0], code)
            self.assertTrue(stored[1].startswith("$argon2id$"))
            self.assertNotIn(QUESTION["answer"], stored[1])
        for credentials in (
            {"code": code},
            QUESTION,
            {"code": code, **QUESTION, "answer": "incorrect synthetic answer for testing"},
        ):
            self.assertEqual(
                self.browser.post(RECOVER, headers=HEADERS, json=data | credentials).status_code, 403
            )
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(
                pool.map(
                    lambda _: (
                        self.browser.post(
                            RECOVER, headers=HEADERS, json=data | QUESTION | {"code": code}
                        ).status_code
                    ),
                    range(2),
                )
            )
        self.assertEqual(sorted(outcomes), [200, 403])
        self.login(self.browser, data["username"], data["password"])
        self.assertEqual(self.browser.get(RECOVERY_SETTINGS).json()["method"], None)
        issued = self.browser.post(
            RECOVERY_SETTINGS, headers=HEADERS, json={"method": "question", **QUESTION}
        )
        self.assertEqual(issued.status_code, 200, issued.text)
        self.assertIsNone(issued.json()["code"])
        self.assertEqual(self.browser.post(RECOVER, headers=HEADERS, json=data | QUESTION).status_code, 429)
        self.app.state.auth.recovery_buckets.clear()
        self.assertEqual(
            self.browser.post(
                RECOVER, headers=HEADERS, json=data | QUESTION | {"password": NEW + "3"}
            ).status_code,
            200,
        )

    def test_password_change_and_revocation_commit_if_new_session_cannot_be_issued(self):
        self.login(self.browser, USERNAME, FIXTURE_PASSWORD)
        repo = self.app.state.repository
        identity = self.app.state.auth.identity(self.browser.cookies.get(COOKIE))
        with patch.object(repo, "issue", side_effect=ValueError("fixture session capacity")):
            changed = self.browser.post(
                "/api/v2/auth/password",
                headers=HEADERS,
                json={"currentPassword": FIXTURE_PASSWORD, "newPassword": NEW},
            )
        self.assertEqual(changed.status_code, 409, changed.text)
        self.assertIn("密码已更新", changed.json()["detail"])
        self.assertEqual(self.browser.get("/api/v2/targets").status_code, 401)
        self.assertEqual(self.admin.get("/api/v2/targets").status_code, 401)
        with repo.db() as db:
            recorded = db.execute(
                "SELECT outcome FROM audit WHERE user_id=? AND device_id=? AND action='password.change'",
                (identity.user_id, identity.device_id),
            ).fetchall()
            self.assertEqual([record["outcome"] for record in recorded], ["success"])
        self.login(self.browser, USERNAME, NEW)

    def test_temporary_password_revokes_old_proofs_and_requires_first_change(self):
        result = self.admin.post(
            "/api/v2/admin/users", headers=HEADERS, json={"username": "fixture-temp", "password": NEW}
        )
        user = result.json()
        self.assertEqual(result.status_code, 201, result.text)
        self.login(self.browser, user["username"], NEW)
        self.assertEqual(self.browser.get("/api/v2/targets").status_code, 403)
        changed = self.browser.post(
            "/api/v2/auth/password", headers=HEADERS, json={"currentPassword": NEW, "newPassword": NEW + "2"}
        )
        self.assertEqual(changed.status_code, 200, changed.text)
        issued = self.browser.post(RECOVERY_SETTINGS, headers=HEADERS, json={"method": "code"})
        self.assertEqual(issued.status_code, 200, issued.text)
        recovery = self.issue("recovery", user["username"])
        endpoint = f"/api/v2/admin/users/{user['id']}/temporary-password"
        self.assertEqual(
            self.browser.post(endpoint, headers=HEADERS, json={"password": NEW + "3"}).status_code, 403
        )
        self.assertEqual(
            self.admin.post(
                f"/api/v2/admin/users/{self.owner}/temporary-password",
                headers=HEADERS,
                json={"password": NEW + "3"},
            ).status_code,
            409,
        )
        reset = self.admin.post(endpoint, headers=HEADERS, json={"password": NEW + "3"})
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertEqual(self.browser.get("/api/v2/targets").status_code, 401)
        self.assertEqual(
            self.browser.post(USE, headers=HEADERS, json=self.body(recovery, NEW + "4")).status_code, 403
        )
        self.assertEqual(
            self.browser.post(
                RECOVER,
                headers=HEADERS,
                json={"username": user["username"], "code": issued.json()["code"], "password": NEW + "4"},
            ).status_code,
            403,
        )
        self.login(self.browser, user["username"], NEW + "3")
        self.assertTrue(self.browser.get("/api/v2/auth/session").json()["mustChangePassword"])
        self.assertEqual(self.browser.get("/api/v2/targets").status_code, 403)
