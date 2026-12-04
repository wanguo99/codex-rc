"""Exercise three independent browser identities against the combined ASGI entry."""

import asyncio
import json
from unittest.mock import patch
from uuid import uuid4

import asyncssh

from codex_rc.central.auth import hash_password
from codex_rc.central.ssh_connector import ApprovedSSHBinding
from codex_rc.central.web import COOKIE, create_central_app
from test_central_catalog import FakeWire, T
from test_combined import CENTRAL, HEADERS, USERNAME, CombinedFixture


class CombinedIsolationTests(CombinedFixture):
    def setUp(self):
        super().setUp()
        self.wires = {}

        def transport(binding, _credential):
            wire = self.wires[binding.username] = FakeWire(binding.username)
            return wire

        def central_app(*args, **kwargs):
            app = create_central_app(*args, **kwargs)
            self.auth = app.state.auth
            self.connections = app.state.connections
            self.connections.transport_factory = transport
            return app

        with self.repository.db(write=True) as db:
            self.repository.insert_user(db, "unlinked-admin", hash_password(CENTRAL), "admin")
        with patch("codex_rc.combined.create_central_app", central_app):
            self.web = self.client(self.owner)

    def login(self, name, *, change_password=False):
        reply = self.web.post(
            "/api/v2/auth/login", headers=HEADERS, json={"username": name, "password": CENTRAL}
        )
        self.assertEqual(reply.status_code, 200, reply.text)
        if change_password:
            reply = self.web.post(
                "/api/v2/auth/password",
                headers=HEADERS,
                json={"currentPassword": CENTRAL, "newPassword": "new-fixture-combined-password"},
            )
            self.assertEqual(reply.status_code, 200, reply.text)
        token = self.web.cookies[COOKIE]
        self.web.cookies.clear()
        return {**HEADERS, "Cookie": f"{COOKIE}={token}"}, self.auth.identity(token)

    def connect_target(self, name, browser, identity):
        registry = self.connections.registry
        binding = ApprovedSSHBinding(
            "192.0.2.1",
            22,
            name,
            f"/fixture/{name}.sock",
            asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode(),
        )
        target = registry.claim(identity, registry.approve(identity.user_id, name, binding))
        base = f"/api/v2/targets/{target}"
        reply = self.web.post(
            base + "/connect",
            headers=browser,
            json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
        )
        self.assertEqual(reply.status_code, 202, reply.text)

        async def wait_online():
            async with asyncio.timeout(4):
                while not self.connections.active[target].online:
                    await asyncio.sleep(0.01)
            return self.connections.active[target].manager.epoch

        epoch = self.web.portal.call(wait_online)
        thread = base + "/threads/" + T
        resumed = self.web.post(
            thread + "/resume", headers=browser, json={"connectionEpoch": epoch, "operationId": str(uuid4())}
        )
        self.assertEqual(resumed.json()["state"], "confirmed")
        return target, thread, epoch

    def test_owner_member_and_admin_with_colliding_upstream_ids(self):
        owner, owner_identity = self.login(USERNAME)
        admin, _ = self.login("unlinked-admin")
        created = self.web.post(
            "/api/v2/admin/users", headers=admin, json={"username": "member", "password": CENTRAL}
        )
        self.assertEqual(created.status_code, 201, created.text)
        member, member_identity = self.login("member", change_password=True)
        self.assertEqual(self.web.get("/api/v1/state", headers=owner).status_code, 200)
        for browser in (member, admin):
            self.assertEqual(self.web.get("/api/v1/state", headers=browser).status_code, 401)
            self.assertEqual(self.web.get("/api/v2/threads", headers=browser).json()["items"], [])
        self.assertEqual(self.wires, {})

        alpha = self.connect_target("alpha", owner, owner_identity)
        beta = self.connect_target("beta", member, member_identity)
        request = json.dumps(
            {
                "id": 42,
                "method": "item/commandExecution/requestApproval",
                "params": {"threadId": T, "command": "fixture", "availableDecisions": ["accept", "decline"]},
            }
        )

        async def emit_requests():
            for wire in self.wires.values():
                await wire.q.put(request)
            async with asyncio.timeout(3):
                while not all(
                    self.connections.active[t].manager.states[T].pending for t in (alpha[0], beta[0])
                ):
                    await asyncio.sleep(0.01)

        self.web.portal.call(emit_requests)
        keys = []
        for name, browser, (target, thread, _), foreign in (
            ("alpha", owner, alpha, beta),
            ("beta", member, beta, alpha),
        ):
            groups = self.web.get("/api/v2/threads", headers=browser).json()["items"]
            self.assertEqual([g["page"]["threads"][0]["title"] for g in groups], [name])
            item = self.web.get(thread + "/transcript", headers=browser).json()["turns"][0]["items"][0]
            self.assertEqual(item["text"], name)
            keys.append(self.web.get(thread + "/interactions", headers=browser).json()["pending"][0]["key"])
            for observer in (browser, admin):
                self.assertEqual(self.web.get(foreign[1] + "/transcript", headers=observer).status_code, 404)
            with self.web.websocket_connect("wss://localhost:7002/api/v2/events", headers=browser) as ws:
                self.assertEqual(set(ws.receive_json()["targets"]), {target})
        with self.web.websocket_connect("wss://localhost:7002/api/v2/events", headers=admin) as ws:
            self.assertEqual(ws.receive_json()["targets"], {})
        self.assertNotEqual(*keys)
        self.assertEqual(self.wires["alpha"].responses, [])
        self.assertEqual(self.wires["beta"].responses, [])
        url = f"{alpha[1]}/interactions/{keys[0]}/responses"
        decision = {"choice": "decline", "operationId": str(uuid4()), "connectionEpoch": alpha[2]}
        for browser in (member, admin):
            self.assertEqual(self.web.post(url, json=decision, headers=browser).status_code, 404)
        for _ in range(2):
            result = self.web.post(url, json=decision, headers=owner).json()
            self.assertEqual(result["state"], "awaiting_confirmation")
        self.assertEqual(self.wires["alpha"].responses, [{"id": 42, "result": {"decision": "decline"}}])
        self.assertEqual(self.wires["beta"].responses, [])
        pending = self.web.get(beta[1] + "/interactions", headers=member).json()["pending"]
        self.assertEqual([p["key"] for p in pending if not p["submitted"]], [keys[1]])
