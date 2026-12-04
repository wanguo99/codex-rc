from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from time import time

from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from fastapi.testclient import TestClient

from codex_rc.central.web import create_central_app, COOKIE
from codex_rc.passwords import needs_upgrade
from test_combined import CombinedFixture, HEADERS, ORIGIN, USERNAME, CENTRAL

TICKETS = "/api/v2/admin/account-tickets"
USE = "/api/v2/auth/account-tickets/consume"
LOGIN = "/api/v2/auth/login"
NEW = "synthetic-invite-user-password"


class AccountTicketTests(CombinedFixture):
    def setUp(self):
        super().setUp()
        self.app = create_central_app(self.central, local_owner_id=self.owner)
        self.admin = self.enterContext(TestClient(self.app, base_url=ORIGIN))
        self.login(self.admin, USERNAME, CENTRAL)
        self.browser = self.enterContext(TestClient(self.app, base_url=ORIGIN))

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
        self.assertFalse(session["canUseLocal"])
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

    def test_login_policy_old_hash_and_device_metadata(self):
        name = "fixture-legacy"
        encoded = Argon2id(
            salt=os.urandom(16), length=32, iterations=1, lanes=1, memory_cost=8192
        ).derive_phc_encoded(NEW.encode())
        self.repository.create_user(name, encoded)
        app = create_central_app(replace(self.central, remember_days=0, initial_password_policy="random"))
        with TestClient(app, base_url=ORIGIN) as client:
            self.assertEqual(client.get("/api/v2/auth/session").json()["rememberDays"], 0)
            cookie = self.login(client, name, NEW).headers["set-cookie"]
            self.assertNotIn("Max-Age", cookie)
            self.assertFalse(needs_upgrade(self.repository.login_record(name)["password_hash"]))
            device = client.get("/api/v2/devices").json()["currentDeviceId"]
            with self.repository.db(write=True) as db:
                db.execute("UPDATE devices SET last_seen=1 WHERE id=?", (device,))
                expiry = db.execute(
                    "SELECT expires_at FROM web_sessions WHERE device_id=?", (device,)
                ).fetchone()[0]
                self.assertLessEqual(expiry - time(), 8 * 3600)
            self.assertEqual(
                client.patch(
                    "/api/v2/devices/" + device, json={"name": "Work browser"}, headers=HEADERS
                ).status_code,
                200,
            )
            item = client.get("/api/v2/devices").json()["items"][0]
            self.assertEqual(item["name"], "Work browser")
            self.assertGreater(item["lastActiveAt"], time() - 20)
            self.assertEqual(
                self.admin.patch(
                    "/api/v2/devices/" + device, json={"name": "other"}, headers=HEADERS
                ).status_code,
                404,
            )
            self.login(client, USERNAME, CENTRAL)
            self.assertEqual(
                client.post(
                    "/api/v2/admin/users",
                    json={"username": "fixture-random", "password": NEW},
                    headers=HEADERS,
                ).status_code,
                422,
            )
            result = client.post(
                "/api/v2/admin/users/generated", json={"username": "fixture-random"}, headers=HEADERS
            )
            self.assertEqual(result.status_code, 201, result.text)
            self.login(client, "fixture-random", result.json()["initialPassword"])
            self.assertTrue(client.get("/api/v2/auth/session").json()["mustChangePassword"])
            self.assertTrue(client.cookies.get(COOKIE))
