"""Release only the verified idle subscription, using isolated synthetic App Servers."""

import asyncio
import json
from unittest.mock import patch
from uuid import uuid4

from catalog_fixture import CatalogFixture, FakeWire
from codex_rc.domain import Pending
from plan_fixture import native_goal
from test_plan_tool import HOME, NEXT_VERSION, config_read, override
from test_sessions import APPROVAL, OTHER, T, metadata


class PlanReleaseApiTests(CatalogFixture):
    async def asyncSetUp(self):
        self.config = config_read(True)
        self.native = dict(metadata(), ephemeral=False, path=f"{HOME}/sessions/thread.jsonl")
        self.readers = []
        self.releases = []
        self.answers = {}
        self.error = None
        self.reply = {"status": "unsubscribed"}
        self.hold = None
        self.allow_resume = False
        original = FakeWire.send

        def reader(primary):
            wire = FakeWire("readonly")
            wire.account_id, wire.account_type = primary.account_id, primary.account_type
            self.readers.append(wire)
            return wire

        async def send(wire, raw):
            msg = json.loads(raw)
            method, params = msg.get("method"), msg.get("params", {})
            if method in ("thread/queue/list", "config/read"):
                self.assertIn(wire, self.readers)
            if method in self.answers:
                result = self.answers[method]
            elif method == "initialize":
                result = {"codexHome": HOME, "userAgent": "codex-rc/0.180.0 (Fixture)"}
            elif method == "config/read":
                result = self.config
            elif method == "thread/read":
                result = {"thread": self.native}
            elif method == "thread/resume":
                result = {"thread": self.native, "model": "fixture", "initialTurnsPage": {"data": []}}
            elif method == "thread/queue/list":
                result = {"data": self.wire.queue_items, "nextCursor": None}
            elif method == "thread/unsubscribe":
                self.releases.append((wire, params, self.manager.plan_release_pending(T)))
                if self.hold is not None:
                    return self.hold.set_result(msg["id"])
                if self.error:
                    return await wire.q.put(json.dumps({"id": msg["id"], "error": self.error}))
                result = self.reply
            else:
                return await original(wire, raw)
            wire.calls.append((method, params))
            await wire.q.put(json.dumps({"id": msg["id"], "result": result}))

        self.enterContext(patch.object(FakeWire, "send", send))
        self.enterContext(patch.object(FakeWire, "history_transport", reader, create=True))
        await super().asyncSetUp()
        self.target = self.ids[0]
        self.manager = self.runtime.active[self.target].manager
        self.wire = self.wires["alpha"]
        self.root = f"/api/v2/targets/{self.target}"
        self.thread = self.root + f"/threads/{T}"
        self.path = self.thread + "/plan-release"
        self.epoch = self.manager.epoch
        self.query = {"epoch": self.epoch}
        for target in self.ids:
            await self.runtime.active[target].manager.scan()
        for wire in [*self.wires.values(), *self.readers]:
            wire.goal = None
            wire.queue_items.clear()
            wire.calls.clear()
        self.state = self.manager.require(T)
        self.assertTrue(self.manager.synchronized and self.state.attached)
        self.assertIn(T, self.manager.verified)

    async def asyncTearDown(self):
        for wire in [*self.wires.values(), *self.readers]:
            self.assertFalse(wire.responses)
            for method, _ in wire.calls:
                self.assertFalse(method.startswith(("turn/", "config/value/", "thread/settings/")))
                self.assertNotIn(
                    method,
                    {
                        "thread/start",
                        "thread/delete",
                        "thread/archive",
                        "thread/goal/set",
                        "thread/goal/clear",
                    },
                )
                if not self.allow_resume:
                    self.assertNotEqual(method, "thread/resume")
        for wire, params, waiting in self.releases:
            self.assertIs(wire, self.wire)
            self.assertEqual(params, {"threadId": T})
            self.assertTrue(waiting)

    def sanitized(self, response):
        for secret in (HOME, "thread.jsonl", "Verify completion criteria", "sha256:", "private-fixture"):
            self.assertNotIn(secret, response.text)

    async def read(self, expected="ready"):
        response = await self.a.get(self.path, params=self.query)
        self.sanitized(response)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual((data["targetId"], data["threadId"], data["epoch"]), (self.target, T, self.epoch))
        self.assertEqual(data["state"], expected, response.text)
        if expected == "ready":
            self.assertRegex(data["revision"], "^[a-f0-9]{64}$")
        else:
            self.assertIsNone(data["revision"])
        return data

    def body(self, revision):
        return {
            "operationId": str(uuid4()),
            "connectionEpoch": self.epoch,
            "expectedRevision": revision,
            "confirmed": True,
        }

    async def submit(self, body, expected="confirmed"):
        response = await self.a.post(self.path, json=body)
        self.sanitized(response)
        self.assertEqual(response.status_code, 200, response.text)
        receipt = response.json()
        self.assertEqual((receipt["targetId"], receipt["threadId"]), (self.target, T))
        self.assertEqual(receipt["action"], "plan_release")
        self.assertEqual(receipt["state"], expected, response.text)
        self.assertEqual(receipt["operationId"], body["operationId"])
        return receipt

    async def test_short_read_burst_queues_only_authorized_plan_checks(self):
        budget = self.app.state.read_budget
        for _ in range(budget.target_limit):
            budget.acquire(self.identity.user_id, self.target)
        tasks = [
            asyncio.create_task(self.a.get(path, params=self.query))
            for path in (self.root + "/plan-tool", self.path)
        ]
        try:
            async with asyncio.timeout(1):
                while len(budget.waiting) != 2:
                    await asyncio.sleep(0.005)
            self.assertEqual((await self.b.get(self.path, params=self.query)).status_code, 404)
            self.assertEqual(len(budget.waiting), 2)
        finally:
            for _ in range(budget.target_limit):
                budget.release(self.identity.user_id, self.target)
            settings, review = await asyncio.gather(*tasks)
        self.assertEqual((settings.status_code, review.status_code), (200, 200))
        self.assertEqual(review.json()["state"], "ready")
        self.assertFalse(budget.waiting or budget.targets or budget.owners)
        self.assertFalse(self.releases)

    async def test_explicit_release_rechecks_all_sources_and_is_idempotent(self):
        snapshot = await self.read()
        self.assertIs(snapshot["enabled"], True)
        self.assertIsNone(snapshot["pendingOperationId"])
        self.assertFalse(self.releases)
        body = self.body(snapshot["revision"])
        receipt = await self.submit(body)
        for method, params in (
            ("thread/read", {"threadId": T, "includeTurns": False}),
            ("thread/goal/get", {"threadId": T}),
        ):
            self.assertGreaterEqual(self.wire.calls.count((method, params)), 2)
        listings = [params for method, params in self.wire.calls if method == "thread/list"]
        self.assertGreaterEqual(len(listings), 2)
        for params in listings:
            self.assertEqual(params["includedThreadIds"], [T])
            self.assertIs(params["currentAccountOnly"], True)
            self.assertIs(params["archived"], False)
        reads = [call for reader in self.readers for call in reader.calls]
        self.assertGreaterEqual(reads.count(("thread/queue/list", {"threadId": T, "limit": 1})), 2)
        self.assertGreaterEqual(sum(m == "config/read" for m, _ in reads), 2)
        self.assertEqual(await self.submit(body), receipt)
        self.assertEqual(len(self.releases), 1)
        self.assertTrue(self.manager.plan_release_pending(T))
        self.assertFalse(self.state.facts().attached)
        self.assertTrue(self.runtime.active[self.ids[1]].manager.require(T).attached)
        self.assertIsNone((await self.read("waiting"))["pendingOperationId"])
        await self.manager.scan()
        self.assertTrue(self.manager.plan_release_pending(T))
        self.assertFalse(self.state.facts().attached)
        index = await self.a.get(self.root + "/pending")
        self.assertTrue(index.json()["complete"], index.text)
        self.assertEqual(index.json()["items"], [])

    async def test_catalog_during_wait_keeps_fresh_activity_from_another_client(self):
        await self.submit(self.body((await self.read())["revision"]))
        self.manager.scan_wakeup.clear()
        self.native.update(
            name="New title",
            status={"type": "active", "activeFlags": ["waitingOnApproval"]},
        )
        response = await self.a.get(self.root + "/threads")
        self.assertEqual(response.status_code, 200, response.text)
        row = next(t for t in response.json()["threads"] if t["id"] == T)
        self.assertEqual((row["title"], row["status"]), ("New title", "active"))
        self.assertEqual(row["flags"], ["waitingOnApproval"])
        self.assertTrue(row["needsAttention"] and row["pendingUncertain"])
        self.assertTrue(row["planReleasePending"] and self.manager.scan_wakeup.is_set())
        self.assertFalse(row["attached"] or row["canSend"])

    async def test_new_approval_during_wait_is_still_visible_and_needs_a_fresh_scan(self):
        await self.submit(self.body((await self.read())["revision"]))
        approval = Pending("late", 9, APPROVAL, {"threadId": T, "command": "private-fixture"})
        with patch.dict(self.state.pending, {approval.key: approval}):
            index = await self.a.get(self.root + "/pending")
            self.sanitized(index)
            self.assertFalse(index.json()["complete"], index.text)
            self.assertEqual(len(index.json()["items"]), 1)
            item = index.json()["items"][0]
            self.assertEqual((item["threadId"], item["pendingCount"]), (T, 1))
            self.assertFalse(item["attached"])
            self.assertFalse(approval.submitted)

    async def test_in_flight_duplicate_only_gets_the_receipt_and_cannot_reattach(self):
        snapshot = await self.read()
        body = self.body(snapshot["revision"])
        settings = self.root + "/plan-tool"
        config = (await self.a.get(settings, params=self.query)).json()
        self.hold = asyncio.get_running_loop().create_future()
        submitted = asyncio.create_task(self.submit(body))
        try:
            request_id = await asyncio.wait_for(self.hold, 3)
            await self.submit(body, "submitting")
            blocked = await self.a.post(self.path, json=self.body(snapshot["revision"]))
            self.assertEqual(blocked.status_code, 409, blocked.text)
            blocked_setting = await self.a.patch(
                settings, json={**self.body(config["revision"]), "enabled": False}
            )
            self.assertEqual(blocked_setting.status_code, 409, blocked_setting.text)
            self.assertEqual(len(self.releases), 1)
            await self.wire.q.put(json.dumps({"id": request_id, "result": self.reply}))
            await asyncio.wait_for(submitted, 3)
        finally:
            if not submitted.done():
                submitted.cancel()
                await asyncio.gather(submitted, return_exceptions=True)
        restored = await self.a.post(
            self.thread + "/resume", json={"connectionEpoch": self.epoch, "operationId": str(uuid4())}
        )
        self.assertEqual(restored.json()["state"], "rejected", restored.text)
        self.assertTrue(self.manager.plan_release_pending(T))
        self.assertEqual(len(self.releases), 1)

    async def test_only_explicit_resume_after_unload_reattaches(self):
        await self.submit(self.body((await self.read())["revision"]))
        self.wire.unloaded.add(T)
        await self.manager.scan()
        self.assertNotIn(T, self.manager.verified)
        self.assertFalse(any(method == "thread/resume" for method, _ in self.wire.calls))
        self.allow_resume = True
        result = await self.a.post(
            self.thread + "/resume", json={"connectionEpoch": self.epoch, "operationId": str(uuid4())}
        )
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertTrue(self.manager.require(T).attached)
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wire.calls), 1)
        self.assertEqual(len(self.releases), 1)

    async def test_preflight_and_dispatch_require_owner_device_epoch_and_origin(self):
        body = self.body("1" * 64)
        self.assertEqual((await self.b.get(self.path, params=self.query)).status_code, 404)
        self.assertEqual((await self.b.post(self.path, json=body)).status_code, 404)
        forged = {"X-RC-Device": "unrelated"}
        self.assertEqual((await self.a.get(self.path, params=self.query, headers=forged)).status_code, 401)
        self.assertEqual((await self.a.post(self.path, json=body, headers=forged)).status_code, 401)
        wrong_origin = await self.a.post(self.path, json=body, headers={"origin": "https://other.invalid"})
        self.assertEqual(wrong_origin.status_code, 403)
        self.assertEqual((await self.a.get(self.path, params={"epoch": "old"})).status_code, 409)
        stale = await self.a.post(self.path, json={**body, "connectionEpoch": "old"})
        self.assertEqual(stale.status_code, 409, stale.text)
        self.assertEqual(stale.json()["code"], "STALE_SCOPE")
        self.assertFalse(self.releases)
        self.assertFalse(any(m == "config/read" for w in self.readers for m, _ in w.calls))

    async def test_other_target_with_identical_thread_id_cannot_reuse_confirmation(self):
        body = self.body((await self.read())["revision"])
        beta = self.ids[1]
        response = await self.a.post(
            f"/api/v2/targets/{beta}/threads/{T}/plan-release",
            json={**body, "connectionEpoch": self.runtime.active[beta].manager.epoch},
        )
        self.assertEqual(response.json()["state"], "rejected", response.text)
        self.assertFalse(self.releases)
        self.assertTrue(self.runtime.active[beta].manager.require(T).attached)

    async def test_target_grant_revoked_after_read_blocks_release_even_for_admin(self):
        body = self.body((await self.read())["revision"])
        with self.app.state.repository.db(write=True) as db:
            db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (self.target,))
        self.assertEqual((await self.a.post(self.path, json=body)).status_code, 404)
        self.assertEqual((await self.a.get(self.path, params=self.query)).status_code, 404)
        self.assertFalse(self.releases)

    async def test_confirmation_is_strict_and_the_browser_cannot_supply_native_arguments(self):
        body = self.body("2" * 64)
        for field in body:
            missing = body.copy()
            del missing[field]
            self.assertEqual((await self.a.post(self.path, json=missing)).status_code, 422)
        for changes in (
            {"confirmed": False},
            {"confirmed": 1},
            {"confirmed": "true"},
            {"expectedRevision": "bad"},
            {"threadId": OTHER},
            {"force": True},
            {"resume": True},
            {"enabled": False},
            {"path": self.native["path"]},
        ):
            response = await self.a.post(self.path, json={**body, **changes})
            self.sanitized(response)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual((await self.a.post(self.path, params=self.query, json=body)).status_code, 422)
        self.assertFalse(self.releases)
        self.assertFalse(any(m == "config/read" for w in self.readers for m, _ in w.calls))

    async def test_requires_an_explicit_unoverridden_setting_and_rechecks_its_version(self):
        body = self.body((await self.read())["revision"])
        self.config = config_read(True, NEXT_VERSION)
        await self.submit(body, "rejected")
        for config in (config_read(), override()):
            self.config = config
            await self.read("unavailable")
            await self.submit(self.body(body["expectedRevision"]), "rejected")
        self.assertFalse(self.releases)
        self.config = config_read(False)
        disabled = await self.read()
        self.assertIs(disabled["enabled"], False)
        await self.submit(self.body(disabled["revision"]))
        self.assertEqual(len(self.releases), 1)

    async def test_native_activity_unsaved_thread_goal_and_queue_prevent_release(self):
        revision = (await self.read())["revision"]
        for changes, state in (
            ({"status": {"type": "active"}}, "busy"),
            ({"path": None}, "unsaved"),
            ({"ephemeral": True}, "unsaved"),
        ):
            with patch.dict(self.native, changes):
                await self.read(state)
                await self.submit(self.body(revision), "rejected")
        # A path alone does not prove it is still in this account's saved list.
        with patch.object(self.wire, "deleted", {T}):
            await self.read("unsaved")
            await self.submit(self.body(revision), "rejected")
        self.wire.goal = native_goal()
        await self.read("goal")
        await self.submit(self.body(revision), "rejected")
        self.wire.goal = None
        self.wire.queue_items = [{"id": "pending", "input": [{"type": "text", "text": "private-fixture"}]}]
        await self.submit(self.body(revision), "rejected")
        self.assertFalse(self.releases)
        self.assertTrue(self.state.attached)

    async def test_missing_or_mismatched_native_evidence_never_means_idle(self):
        revision = (await self.read())["revision"]
        for method, result in (
            ("thread/read", {"thread": {**self.native, "id": OTHER}}),
            ("thread/goal/get", {}),
            ("thread/goal/get", {"goal": native_goal(threadId=OTHER, status="complete")}),
            ("thread/goal/get", {"goal": native_goal(status="unknown")}),
            ("thread/queue/list", {}),
            ("thread/queue/list", {"data": [], "nextCursor": "more"}),
        ):
            with self.subTest(method=method, result=result), patch.dict(self.answers, {method: result}):
                await self.submit(self.body(revision), "rejected")
                self.assertFalse(self.releases)
        self.wire.goal = native_goal(status="complete")
        await self.read()

    async def test_pending_approval_and_uncertain_interaction_block_release(self):
        revision = (await self.read())["revision"]
        approval = Pending("approval", 5, APPROVAL, {"threadId": T})
        with patch.dict(self.state.pending, {approval.key: approval}):
            await self.read("pending")
            await self.submit(self.body(revision), "rejected")
            self.assertFalse(approval.submitted)
        with patch.object(self.state, "pending_uncertain", True):
            await self.submit(self.body(revision), "rejected")
        self.assertFalse(self.releases)

    async def race_before_send(self, on_send):
        body = self.body((await self.read())["revision"])
        rpc = self.runtime.active[self.target].rpc
        original = rpc.send

        async def race(message, *, before_send=None):
            if message.get("method") == "thread/unsubscribe":
                on_send()
            return await original(message, before_send=before_send)

        with patch.object(rpc, "send", race):
            await self.submit(body, "rejected")
        self.assertFalse(self.manager.plan_release_pending(T))
        self.assertTrue(self.state.attached)
        self.assertFalse(self.releases)

    async def test_activity_between_native_checks_and_final_dispatch_cancels_the_release(self):
        def start():
            self.state.active_turn = "another-client-started"

        await self.race_before_send(start)
        self.assertEqual(self.state.active_turn, "another-client-started")

    async def test_goal_activated_after_preflight_cancels_the_release(self):
        def activate():
            self.wire.goal = native_goal()
            self.manager.event(
                {"method": "thread/goal/updated", "params": {"threadId": T, "goal": self.wire.goal}},
                self.manager.last_seq + 1,
            )

        await self.race_before_send(activate)
        self.assertIsNotNone(self.wire.goal)

    async def test_explicit_native_refusal_keeps_monitoring_and_never_resubscribes(self):
        body = self.body((await self.read())["revision"])
        self.error = {"code": -32601, "message": "private-fixture"}
        receipt = await self.submit(body, "rejected")
        self.assertEqual(await self.submit(body, "rejected"), receipt)
        self.assertFalse(self.manager.plan_release_pending(T))
        self.assertTrue(self.state.facts().attached)
        self.assertEqual(len(self.releases), 1)

    async def test_unknown_response_is_recoverable_without_replaying_or_resuming(self):
        body = self.body((await self.read())["revision"])
        self.error = {"code": -32000, "message": "private-fixture"}
        receipt = await self.submit(body, "unknown")
        self.assertEqual(await self.submit(body, "unknown"), receipt)
        waiting = await self.read("waiting")
        self.assertEqual(waiting["pendingOperationId"], body["operationId"])
        path = self.root + "/operations/" + body["operationId"]
        self.assertEqual((await self.a.get(path)).json(), receipt)
        another = await self.a.post(self.path, json=self.body(body["expectedRevision"]))
        self.assertEqual(another.status_code, 409)
        self.assertTrue((await self.a.post(path + "/review")).json()["reviewed"])
        self.assertIsNone((await self.read("waiting"))["pendingOperationId"])
        self.assertEqual(len(self.releases), 1)
