"""Central authorization integration regressions using an isolated synthetic App Server fixture."""

import asyncio
import json
from functools import partial
from time import time
from unittest.mock import patch
from uuid import uuid4

import httpx

from codex_rc.central.web import COOKIE
from test_sessions import T


from central_catalog_fixture import CatalogFixture


class CatalogAuthorizationTests(CatalogFixture):
    async def test_recent_confirmation_invalidates_inflight_write_snapshot(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        body = {"connectionEpoch": self.runtime.active[target].manager.epoch, "operationId": str(uuid4())}
        base = f"/api/v2/targets/{target}/threads/{T}"
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        wire.pause_catalog = asyncio.Event()
        observed = len(wire.calls)
        action = asyncio.create_task(
            self.a.post(
                base + "/messages",
                json={**body, "operationId": str(uuid4()), "text": "fixture", "expectedTurnId": None},
            )
        )
        try:
            async with asyncio.timeout(3):
                while not any(method == "thread/list" for method, _ in wire.calls[observed:]):
                    await asyncio.sleep(0.01)
            with patch("codex_rc.central.auth.verify_password", return_value=True):
                confirmation = await self.a.post("/api/v2/auth/confirm", json={"password": "fixture"})
            self.assertEqual(confirmation.status_code, 200)
        finally:
            wire.pause_catalog.set()
        reply = await action
        self.assertEqual(reply.status_code, 403)
        self.assertFalse(any(method.startswith("turn/") for method, _ in wire.calls))
        self.assertEqual((await self.a.get(base + "/control")).status_code, 200)

    async def test_recent_auth_boundary_matches_transaction_policy(self):
        from codex_rc.central.web_identity import RECENT_SECONDS

        now = time()
        repo = self.app.state.repository
        for age, allowed in ((RECENT_SECONDS - 1, True), (RECENT_SECONDS, False)):
            with self.subTest(age=age):
                with repo.db(write=True) as db:
                    db.execute(
                        "UPDATE web_sessions SET issued_at=? WHERE device_id=?",
                        (now - age, self.identity.device_id),
                    )
                with patch("codex_rc.central.web.time", return_value=now):
                    session = await self.a.get("/api/v2/auth/session")
                self.assertEqual(session.json()["needsConfirmation"], not allowed)
                identity = self.app.state.auth.identity(self.a.cookies.get(COOKIE))
                with (
                    patch("codex_rc.central.web_identity.time", return_value=now),
                    repo.db() as db,
                ):
                    for check in (
                        partial(self.runtime.registry.require_active, recent=True),
                        repo.require_admin,
                    ):
                        if allowed:
                            check(db, identity)
                        else:
                            with self.assertRaises(PermissionError):
                                check(db, identity)

    async def test_revoke_during_upstream_read_discards_reply(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        wire.pause = asyncio.Event()
        task = asyncio.create_task(self.a.get(f"/api/v2/targets/{target}/threads/{T}/transcript"))
        async with asyncio.timeout(2):
            while not any(m == "thread/items/list" for m, _ in wire.calls):
                await asyncio.sleep(0.01)
        with self.runtime.registry.repo.db() as db:
            approval = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (target,)).fetchone()[
                0
            ]
        self.runtime.registry.revoke(approval)
        wire.pause.set()
        reply = await task
        self.assertEqual(reply.status_code, 404)
        self.assertNotIn("alpha", reply.text)
        self.assertEqual(
            [g["targetId"] for g in (await self.a.get("/api/v2/threads")).json()["items"]], [self.ids[1]]
        )

    async def test_private_business_requests_authorize_without_frontend_identity_preflight(self):
        """Each business endpoint is its own authority, not a prior browser GET."""
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        thread = base + f"/threads/{T}"
        headers = {"X-RC-Device": self.identity.device_id}
        paths = (
            base + "/threads",
            base + "/pending",
            thread + "/transcript",
            thread + "/control",
            thread + "/interactions",
            base + "/operations?threadId=" + T,
            base + "/preferences",
            base + "/limits",
        )
        for path in paths:
            with self.subTest(path=path.rsplit("/", 1)[-1]):
                self.assertEqual((await self.a.get(path, headers=headers)).status_code, 200)
                self.assertEqual(
                    (await self.a.get(path, headers={"X-RC-Device": "fixture-other-device"})).status_code,
                    401,
                )
                self.assertEqual((await self.b.get(path)).status_code, 404)
        wire = self.wires["alpha"]
        before = len(wire.calls)
        response = await self.a.post(
            thread + "/messages",
            headers={"X-RC-Device": "fixture-other-device"},
            json={
                "connectionEpoch": self.runtime.active[target].manager.epoch,
                "operationId": str(uuid4()),
                "text": "synthetic-only",
                "expectedTurnId": None,
            },
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(len(wire.calls), before)

    async def test_revoked_device_cannot_receive_late_read_even_with_owner_peer_online(self):
        target = self.ids[0]
        path = f"/api/v2/targets/{target}/threads/{T}/transcript"
        entry = self.runtime.active[target]
        repo = self.app.state.repository
        token = "fixture-second-owner-device"
        repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        peer = self.app.state.auth.identity(token)
        wire = self.wires["alpha"]
        wire.pause = asyncio.Event()
        observed = len(wire.calls)
        task = asyncio.create_task(self.a.get(path, headers={"X-RC-Device": self.identity.device_id}))
        async with asyncio.timeout(2):
            while not any(method == "thread/items/list" for method, _ in wire.calls[observed:]):
                await asyncio.sleep(0.01)
        repo.revoke(self.identity.user_id, self.identity.device_id)
        wire.pause.set()
        reply = await task
        self.assertIn(reply.status_code, (401, 403))
        self.assertNotIn("turns", reply.json())
        self.assertEqual((await self.a.get(path)).status_code, 401)
        async with httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin, "X-RC-Device": peer.device_id},
            cookies={COOKIE: token},
        ) as web:
            self.assertEqual((await web.get(path)).status_code, 200)
        self.assertIs(self.runtime.active[target], entry)

    async def test_changed_account_invalidates_slow_read_cursor_and_queued_notifications(self):
        from codex_rc.central.notifications import Notice

        target = self.ids[0]
        base = "/api/v2/targets/" + target
        cursor = (await self.a.get(base + "/threads")).json()["nextCursor"]
        entry = self.runtime.active[target]
        epoch = entry.manager.epoch
        wire = self.wires["alpha"]
        push = self.app.state.push
        notice = Notice(self.identity, target, epoch, "fixture-scope", "attention", T)
        disconnected = Notice(
            self.identity, target, epoch, "fixture-scope", "connection", None, entry.operation
        )
        self.assertTrue(push.still_current(notice))
        wire.pause = asyncio.Event()
        read = asyncio.create_task(self.a.get(base + "/threads/" + T + "/transcript"))
        async with asyncio.timeout(3):
            while not any(method == "thread/items/list" for method, _ in wire.calls):
                await asyncio.sleep(0.01)
            await wire.q.put(json.dumps({"method": "account/updated", "params": {}}))
            while entry.manager.epoch == epoch:
                await asyncio.sleep(0.01)
        wire.pause.set()
        response = await read
        self.assertIn(response.status_code, (409, 503))
        self.assertNotIn("alpha", response.text)
        self.assertFalse(push.still_current(notice))
        async with asyncio.timeout(4):
            while target in self.runtime.active:
                await asyncio.sleep(0.02)
        self.assertTrue(push.still_current(disconnected))
        result = await self.a.post(
            base + "/connect", json={"method": "password", "password": "fixture", "operationId": str(uuid4())}
        )
        self.assertEqual(result.status_code, 202)
        self.assertFalse(push.still_current(disconnected))
        async with asyncio.timeout(4):
            while not self.runtime.active[target].online:
                await asyncio.sleep(0.02)
        self.assertEqual((await self.a.get(base + "/threads", params={"cursor": cursor})).status_code, 409)
        self.assertEqual((await self.a.get(base + "/threads/" + T + "/interactions")).json()["pending"], [])
        self.assertFalse(push.still_current(notice))
        self.assertEqual((await self.a.get(f"/api/v2/targets/{self.ids[1]}/threads")).status_code, 200)

    async def test_web_target_removal_audit_failure_preserves_live_authorization(self):
        target = self.ids[0]
        repo = self.runtime.registry.repo
        with repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fixture_remove BEFORE INSERT ON audit WHEN NEW.action='target.remove'
                       BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        path = "/api/v2/targets/" + target
        self.assertEqual((await self.a.delete(path)).status_code, 503)
        self.assertEqual((await self.a.get(path + "/threads")).status_code, 200)
        with repo.db(write=True) as db:
            db.execute("DROP TRIGGER fixture_remove")
        self.assertEqual((await self.a.delete(path)).status_code, 200)
        self.assertEqual((await self.a.get(path + "/threads")).status_code, 404)
        with repo.db() as db:
            rows = db.execute(
                "SELECT user_id,device_id FROM audit WHERE object_id=? AND action='target.remove'", (target,)
            ).fetchall()
            self.assertEqual([tuple(row) for row in rows], [(self.identity.user_id, self.identity.device_id)])

    async def test_revoke_before_control_delivery(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        body = {"connectionEpoch": epoch, "operationId": str(uuid4())}
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        wire.pause_catalog = asyncio.Event()
        observed = len(wire.calls)
        action = asyncio.create_task(
            self.a.post(
                base + "/messages",
                json={**body, "operationId": str(uuid4()), "text": "fixture", "expectedTurnId": None},
            )
        )
        async with asyncio.timeout(2):
            while len(wire.calls) == observed:
                await asyncio.sleep(0.01)
        with self.runtime.registry.repo.db() as db:
            approval = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (target,)).fetchone()[
                0
            ]
        self.runtime.registry.revoke(approval)
        wire.pause_catalog.set()
        self.assertEqual((await action).status_code, 404)
        self.assertFalse(any(m.startswith("turn/") for m, _ in wire.calls))
