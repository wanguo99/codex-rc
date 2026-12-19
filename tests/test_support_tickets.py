"""The support inbox is not a grant to access users' Codex environments."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from tab_client import TabClient as TestClient

from codex_rc.central.repository import SCHEMA_VERSION
from codex_rc.central.web import create_central_app
from codex_rc.passwords import hash_password
from central_fixture import CentralFixture, HEADERS, ORIGIN, USERNAME, CENTRAL

TICKETS = "/api/v2/support/tickets"
PASSWORD = "synthetic-support-user-password"


class SupportTicketTests(CentralFixture):
    def setUp(self):
        super().setUp()
        # Explicitly exercise upgrade from the deployed v20 schema.
        with self.repository.db(write=True) as db:
            self.repository.upgrade(db, 20)
            for name, role in [
                ("fixture-reporter", "user"),
                ("fixture-other", "user"),
                ("fixture-helper", "admin"),
            ]:
                self.repository.insert_user(db, name, hash_password(PASSWORD), role)
            self.repository.upgrade(db, SCHEMA_VERSION, allow_upgrade=True)
        self.app = create_central_app(self.central)
        self.admin = self.client_for(USERNAME, CENTRAL)
        self.reporter = self.client_for("fixture-reporter")
        self.other = self.client_for("fixture-other")
        self.helper = self.client_for("fixture-helper")

    def client_for(self, name, password=PASSWORD):
        client = self.enterContext(TestClient(self.app, base_url=ORIGIN))
        self.assertEqual(
            client.post(
                "/api/v2/auth/login", headers=HEADERS, json={"username": name, "password": password}
            ).status_code,
            200,
        )
        return client

    @staticmethod
    def payload(**kwargs):
        return {
            "requestId": str(uuid4()),
            "title": "Fixture issue",
            "description": "Synthetic description",
            **kwargs,
        }

    def create(self, client, **kwargs):
        response = client.post(TICKETS, headers=HEADERS, json=self.payload(**kwargs))
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    @staticmethod
    def transition(client, ticket, action, side="requester", revision=None):
        return client.post(
            f"{TICKETS}/{ticket['id']}/transition",
            headers=HEADERS,
            json={"revision": revision or ticket["revision"], "action": action, "side": side},
        )

    @staticmethod
    def reply(client, ticket, text, side="requester"):
        return client.post(
            f"{TICKETS}/{ticket['id']}/replies",
            headers=HEADERS,
            json={"revision": ticket["revision"], "body": text, "side": side},
        )

    def test_owner_scope_admin_inbox_and_authentication(self):
        ticket = self.create(self.reporter)
        mine = self.create(self.admin)
        other = self.create(self.other)
        path = TICKETS + "/" + ticket["id"]
        self.assertEqual({x["id"] for x in self.reporter.get(TICKETS).json()["items"]}, {ticket["id"]})
        self.assertEqual({x["id"] for x in self.admin.get(TICKETS).json()["items"]}, {mine["id"]})
        self.assertEqual(
            {x["id"] for x in self.admin.get(TICKETS + "?scope=all").json()["items"]},
            {ticket["id"], mine["id"], other["id"]},
        )
        self.assertEqual(self.reporter.get(TICKETS + "?scope=all").status_code, 403)
        self.assertEqual(self.reporter.get(TICKETS + "?assigned=me").status_code, 403)
        self.assertEqual(
            len(self.admin.get(TICKETS + "?scope=all&assigned=unassigned&priority=normal").json()["items"]), 3
        )
        self.assertEqual(self.admin.get(TICKETS + "?scope=all&assigned=me").json()["items"], [])
        self.assertEqual(self.other.get(path).status_code, 404)
        self.assertEqual(self.other.get(path + "/history").status_code, 404)
        self.assertEqual(self.reply(self.other, ticket, "Denied").status_code, 404)
        self.assertEqual(self.reply(self.reporter, ticket, "Impersonation", "support").status_code, 403)
        self.assertEqual(self.transition(self.reporter, ticket, "claim", "support").status_code, 403)
        self.assertEqual(self.reply(self.admin, ticket, "Impersonation").status_code, 403)
        self.assertEqual(self.admin.get(path).json()["description"], "Synthetic description")
        self.assertEqual(self.reporter.get("/api/v2/auth/session").json()["supportTickets"], True)
        anonymous = self.enterContext(TestClient(self.app, base_url=ORIGIN))
        self.assertEqual(anonymous.get(TICKETS).status_code, 401)
        self.assertEqual(anonymous.post(TICKETS, headers=HEADERS, json=self.payload()).status_code, 401)
        self.assertEqual(
            self.reporter.post(
                TICKETS, headers={"Origin": "https://invalid.example"}, json=self.payload()
            ).status_code,
            403,
        )
        self.assertEqual(self.reporter.get(TICKETS, headers={"x-rc-device": "wrong"}).status_code, 401)
        # All inbox access is distinct from environment authorization.
        self.assertEqual(self.admin.get("/api/v2/targets").json()["items"], [])
        slot = "/api/v2/tabs/" + "a" * 32
        self.assertEqual(self.admin.get(slot + "/support/tickets").status_code, 401)
        self.assertEqual(
            self.admin.post(
                slot + "/auth/login",
                headers=HEADERS,
                json={"username": "fixture-reporter", "password": PASSWORD},
            ).status_code,
            200,
        )
        self.assertEqual(self.admin.get(slot + "/support/tickets?scope=all").status_code, 403)
        self.assertEqual(
            {x["id"] for x in self.admin.get(slot + "/support/tickets").json()["items"]}, {ticket["id"]}
        )
        self.assertEqual(len(self.admin.get(TICKETS + "?scope=all").json()["items"]), 3)

        with self.repository.db() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_claim_reply_resolve_close_reopen_and_history(self):
        ticket = self.create(self.reporter, category="connection", priority="high")
        self.assertEqual(self.transition(self.admin, ticket, "resolve", "support").status_code, 409)
        first = self.transition(self.admin, ticket, "claim", "support")
        self.assertEqual(first.status_code, 200, first.text)
        claimed = first.json()
        self.assertEqual((claimed["status"], claimed["handler"]), ("in_progress", USERNAME))
        self.assertEqual(self.transition(self.helper, claimed, "resolve", "support").status_code, 409)
        self.assertEqual(self.transition(self.helper, ticket, "claim", "support").status_code, 409)
        claimed = self.transition(self.helper, claimed, "claim", "support").json()
        self.assertEqual(claimed["handler"], "fixture-helper")
        result = self.reply(self.helper, claimed, "Fixture response", "support")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.reply(self.helper, claimed, "Stale reply", "support").status_code, 409)
        reply = self.reply(self.reporter, result.json(), "Fixture follow-up").json()
        resolved = self.transition(self.helper, reply, "resolve", "support").json()
        self.assertEqual(resolved["status"], "resolved")
        closed = self.transition(self.reporter, resolved, "close").json()
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(self.reply(self.reporter, closed, "Late reply").status_code, 409)
        reopened = self.transition(self.reporter, closed, "reopen").json()
        self.assertEqual((reopened["status"], reopened["handler"]), ("open", None))
        path = f"{TICKETS}/{ticket['id']}/history"
        history = self.reporter.get(path).json()["items"]
        self.assertEqual(
            [e["kind"] for e in history], ["claim", "claim", "reply", "reply", "resolve", "close", "reopen"]
        )
        self.assertEqual(
            [e["side"] for e in history],
            ["support", "support", "support", "requester", "support", "requester", "requester"],
        )
        recent = self.admin.get(path + "?limit=2").json()
        self.assertTrue(recent["hasMore"])
        earlier = self.admin.get(path + f"?limit=10&before={recent['items'][0]['revision']}").json()
        self.assertEqual(earlier["items"] + recent["items"], history)
        with self.repository.db() as db:
            audits = db.execute("SELECT action,object_id FROM audit WHERE action LIKE 'support.%'").fetchall()
            self.assertEqual(len(audits), 8)
            self.assertEqual({row["object_id"] for row in audits}, {ticket["id"]})

    def test_idempotency_validation_and_concurrent_claim(self):
        body = self.payload()
        a = self.reporter.post(TICKETS, headers=HEADERS, json=body)
        b = self.reporter.post(TICKETS, headers=HEADERS, json=body)
        self.assertEqual((a.status_code, b.status_code), (201, 201))
        self.assertEqual(a.json(), b.json())
        self.assertEqual(
            self.reporter.post(TICKETS, headers=HEADERS, json=body | {"title": "changed"}).status_code, 409
        )
        for update in (
            {"title": " "},
            {"description": " "},
            {"priority": "bad"},
            {"status": "closed"},
            {"description": "x" * 5001},
        ):
            self.assertEqual(
                self.reporter.post(TICKETS, headers=HEADERS, json=self.payload(**update)).status_code, 422
            )
        ticket = a.json()
        with ThreadPoolExecutor(2) as pool:
            responses = list(
                pool.map(
                    lambda client: self.transition(client, ticket, "claim", "support"),
                    [self.admin, self.helper],
                )
            )
        self.assertEqual(sorted(res.status_code for res in responses), [200, 409])
        self.assertEqual(
            self.admin.get(TICKETS + "?scope=all&status=in_progress").json()["items"][0]["id"], ticket["id"]
        )
        self.assertEqual(self.admin.get(TICKETS + "?limit=0").status_code, 422)
