"""Only synthetic native writes and private SQLite fixtures."""

import asyncio

from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from catalog_fixture import CatalogFixture
from test_directory_tree import DirectoryListing
from test_sessions import T


class WriteFixture(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.target = self.ids[0]
        self.base = "/api/v2/targets/" + self.target
        self.thread = self.base + "/threads/" + T
        self.entry = self.runtime.active[self.target]
        self.epoch = self.entry.manager.epoch
        self.wire = self.wires["alpha"]
        self.repo = self.runtime.registry.repo

    def body(self, **kwargs):
        return {"operationId": str(uuid4()), "connectionEpoch": self.epoch, **kwargs}

    def calls(self, name):
        return [params for method, params in self.wire.calls if method == name]

    async def attach(self):
        response = await self.a.post(self.thread + "/resume", json=self.body())
        self.assertEqual(response.json()["state"], "confirmed")

    def record_path(self, body):
        return self.base + "/operations/" + body["operationId"]

    def before_dispatch(self, response, code, status=422):
        self.assertEqual(response.status_code, status, response.text)
        data = response.json()
        self.assertEqual(data["code"], code)
        self.assertEqual((data["phase"], data["nextAction"]), ("before_dispatch", "correct"))
        UUID(data["requestId"])


class ReceiptTests(WriteFixture):
    async def test_stale_epoch_refuses_only_an_unregistered_message(self):
        await self.attach()
        path = self.thread + "/messages"
        body = self.body(text="synthetic input", expectedTurnId=None)
        stale = {**body, "connectionEpoch": "previous"}
        self.before_dispatch(await self.a.post(path, json=stale), "STALE_SCOPE", 409)
        self.assertFalse(self.calls("turn/start"))
        self.assertEqual((await self.a.get(self.record_path(body))).status_code, 404)
        with self.repo.db() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM central_operations WHERE target_id=? AND operation_id=?",
                    (self.target, body["operationId"]),
                ).fetchone()
            )

        # A new, explicit send is now possible. Once dispatched its ID stays
        # reserved even when its native reply was lost and the next epoch is stale.
        call = self.entry.rpc.call

        async def lose_native_reply(method, *args, **kwargs):
            result = await call(method, *args, **kwargs)
            if method == "turn/start":
                raise ConnectionResetError("synthetic lost reply")
            return result

        with patch.object(self.entry.rpc, "call", lose_native_reply):
            result = await self.a.post(path, json=body)
        self.assertTrue(self.wire.active_turn)
        self.assertEqual(result.json()["state"], "unknown", result.text)
        with patch.object(self.entry.usage, "account_identity", side_effect=TimeoutError()):
            hidden = await self.a.post(path, json=stale)
        self.assertEqual(hidden.status_code, 404, hidden.text)
        self.assertEqual(hidden.json()["phase"], "unverified")
        self.assertEqual(hidden.json()["nextAction"], "reconcile")
        conflict = await self.a.post(path, json=stale)
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["code"], "OPERATION_ID_CONFLICT")
        self.assertEqual(conflict.json()["phase"], "unverified")
        self.assertEqual(conflict.json()["nextAction"], "reconcile")
        self.assertEqual((await self.a.post(path, json=body)).json(), result.json())
        self.assertEqual(len(self.calls("turn/start")), 1)

    async def post_then_lose_visibility(self, path, body):
        identity = await self.entry.usage.account_identity()
        with patch.object(
            self.entry.usage, "account_identity", side_effect=[identity, identity, TimeoutError()]
        ):
            response = await self.a.post(path, json=body)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertNotIn(T, response.text)
        self.assertEqual(response.json()["nextAction"], "reconcile")
        self.assertNotEqual(response.json().get("phase"), "before_dispatch")
        record = self.record_path(body)
        self.assertEqual((await self.b.get(record)).status_code, 404)
        receipt = (await self.a.get(record)).json()
        self.assertEqual(receipt["operationId"], body["operationId"])
        self.assertEqual(receipt["targetId"], self.target)
        self.assertEqual(receipt["state"], "confirmed")
        self.assertFalse(receipt["reviewed"])
        self.assertEqual((await self.a.post(path, json=body)).json(), receipt)
        return receipt

    async def test_message_after_private_404_is_confirmed_by_exact_id(self):
        await self.attach()
        receipt = await self.post_then_lose_visibility(
            self.thread + "/messages", self.body(text="synthetic input", expectedTurnId=None)
        )
        self.assertEqual((receipt["threadId"], receipt["action"]), (T, "message"))
        self.assertEqual(len(self.calls("turn/start")), 1)

    async def test_signed_directory_create_after_private_404_returns_new_thread(self):
        cwd = self.wire.cwd
        listing = DirectoryListing(cwd, {cwd: []})
        self.wire.open_project_sftp = AsyncMock(return_value=listing)
        page = await self.a.post(self.base + "/directory-tree", json={"connectionEpoch": self.epoch})
        body = self.body(cwd=cwd, directoryToken=page.json()["selectionToken"])
        receipt = await self.post_then_lose_visibility(self.base + "/threads", body)
        self.assertIn(receipt["threadId"], self.wire.created)
        self.assertEqual(receipt["action"], "create")
        self.assertEqual((await self.a.get(self.base + "/operations")).json()["items"], [receipt])
        self.assertEqual(listing.visits, [cwd, cwd])
        self.assertEqual(self.calls("fs/getMetadata"), [{"path": cwd}])
        self.assertEqual(self.calls("thread/start"), [{"cwd": cwd}])
        self.assertFalse(self.calls("turn/start"))

    async def test_settings_distinguish_unset_clear_and_value(self):
        await self.attach()
        path = self.thread + "/settings"
        base = self.body(model="fixture")
        result = await self.a.patch(path, json=base)
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        for tier in (None, "priority"):
            response = await self.a.patch(path, json={**base, "serviceTier": tier})
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(response.json()["code"], "OPERATION_ID_CONFLICT")
            self.assertEqual(response.json()["nextAction"], "reconcile")
        self.assertEqual(self.calls("thread/settings/update"), [{"threadId": T, "model": "fixture"}])
        another = await self.a.patch(path, json=self.body(serviceTier=None))
        self.assertEqual(another.json()["state"], "confirmed")
        self.assertEqual(self.calls("thread/settings/update")[-1], {"threadId": T, "serviceTier": None})

    async def test_missing_native_identity_prevents_new_dispatch(self):
        body = self.body()
        with patch.object(self.entry.usage, "account_identity", side_effect=TimeoutError()):
            response = await self.a.post(self.thread + "/resume", json=body)
        self.before_dispatch(response, "NATIVE_IDENTITY_UNAVAILABLE", 409)
        self.assertFalse(self.calls("thread/resume"))
        self.assertEqual((await self.a.get(self.record_path(body))).status_code, 404)

    async def test_accountless_creation_and_message_keep_existing_authorization(self):
        self.wire.account_type = None
        cwd = self.wire.cwd
        self.wire.open_project_sftp = AsyncMock(return_value=DirectoryListing(cwd, {cwd: []}))
        page = await self.a.post(self.base + "/directory-tree", json={"connectionEpoch": self.epoch})
        body = self.body(cwd=cwd, directoryToken=page.json()["selectionToken"])
        result = await self.a.post(self.base + "/threads", json=body)
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual(self.calls("thread/start"), [{"cwd": cwd}])
        self.assertEqual((await self.a.post(self.base + "/threads", json=body)).json(), result.json())
        self.assertEqual(len(self.calls("thread/start")), 1)
        self.assertEqual((await self.b.get(self.record_path(body))).status_code, 404)
        self.assertIsNone(await self.entry.usage.account_scope())
        await self.attach()
        message = await self.a.post(
            self.thread + "/messages", json=self.body(text="accountless input", expectedTurnId=None)
        )
        self.assertEqual(message.json()["state"], "confirmed", message.text)
        self.wire.account_type = "chatgpt"
        self.assertEqual((await self.a.get(self.record_path(body))).status_code, 404)
        self.assertEqual(self.entry.manager.epoch, self.epoch)
        self.assertTrue(self.entry.manager.connected)
        preferences = (await self.a.get(self.base + "/preferences")).json()
        self.assertTrue(preferences["writable"])
        self.assertEqual(preferences["revision"], 0)
        self.assertEqual((await self.a.get(self.record_path(body))).status_code, 404)
        self.assertEqual(len(self.calls("turn/start")), 1)

    async def test_api_key_connection_can_resume_a_session(self):
        self.wire.account_type = "apiKey"
        await self.attach()
        self.assertIsNone(await self.entry.usage.account_scope())

    async def test_accountless_unknown_receipt_remains_reviewable_after_disconnect(self):
        self.wire.account_type = None
        await self.attach()
        self.wire.fail_write = True
        body = self.body(text="fixture uncertain write", expectedTurnId=None)
        result = await self.a.post(self.thread + "/messages", json=body)
        self.assertEqual(result.json()["state"], "unknown", result.text)
        await self.a.post(self.base + "/disconnect")
        record = self.record_path(body)
        self.assertEqual((await self.b.get(record)).status_code, 404)
        self.assertIsNone((await self.a.get(record)).json()["threadId"])
        outcome = (await self.a.post(record + "/review")).json()
        self.assertEqual(
            (outcome["state"], outcome["reviewed"], outcome["threadId"]), ("unknown", True, None)
        )

    async def test_last_identity_timeout_refuses_dispatch_and_releases_guard(self):
        body = self.body()
        identity = await self.entry.usage.account_identity()
        with patch.object(
            self.entry.usage, "account_identity", side_effect=[identity, TimeoutError(), identity]
        ):
            result = await self.a.post(self.thread + "/resume", json=body)
        self.assertEqual(result.json()["state"], "rejected", result.text)
        self.assertFalse(self.calls("thread/resume"))
        self.assertEqual((await self.a.post(self.thread + "/resume", json=body)).json(), result.json())
        self.assertFalse(self.calls("thread/resume"))
        await self.attach()
        self.assertEqual(len(self.calls("thread/resume")), 1)

    async def test_dispatch_check_isolated_across_tasks_and_cancelled_before_claim(self):
        rpc = self.entry.rpc
        entered = asyncio.Event()
        claims = []

        async def check():
            await rpc.call("account/read", {"refreshToken": False})
            entered.set()
            await asyncio.Event().wait()

        async def guarded():
            with rpc.check_dispatch(check):
                await rpc.respond(19, {}, before_send=lambda: claims.append("cancelled"))

        task = asyncio.create_task(guarded())
        try:
            await asyncio.wait_for(entered.wait(), 1)
            await asyncio.wait_for(rpc.respond(20, {}, before_send=lambda: claims.append("peer")), 1)
        finally:
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(claims, ["peer"])
        self.assertEqual(self.wire.responses, [{"id": 20, "result": {}}])
        self.assertFalse(rpc._dispatch_checks)

    async def test_create_rechecks_native_account_after_directory_validation(self):
        original = self.entry.rpc.call

        async def switch_after_metadata(method, *args, **kwargs):
            result = await original(method, *args, **kwargs)
            if method == "fs/getMetadata":
                self.wire.account_id = "second-synthetic"
            return result

        with patch.object(self.entry.rpc, "call", switch_after_metadata):
            denied = await self.a.post(self.base + "/threads", json=self.body(cwd=self.wire.cwd))
        self.assertTrue(self.calls("fs/getMetadata"))
        self.assertFalse(self.calls("thread/start"))
        self.assertIn(denied.status_code, (404, 409))
        self.assertFalse(self.entry.manager.connected)

    async def test_switching_native_account_never_reuses_cached_authorization(self):
        body = self.body()
        self.assertEqual((await self.a.post(self.thread + "/resume", json=body)).status_code, 200)
        self.wire.account_id = "another-synthetic-account"
        receipt = await self.a.get(self.record_path(body))
        self.assertEqual(receipt.status_code, 404, receipt.text)
        self.assertNotIn(T, receipt.text)
        self.assertEqual((await self.a.get(self.base + "/operation-history")).json()["items"], [])
        duplicate = await self.a.post(self.thread + "/resume", json=body)
        self.assertIn(duplicate.status_code, (404, 409))
        self.assertNotIn(T, duplicate.text)
        self.assertEqual(len(self.calls("thread/resume")), 1)

    async def test_validation_proves_refusal_without_echoing_sensitive_input(self):
        invalid = await self.a.post(
            self.thread + "/messages", json=self.body(text="private draft", unexpected=True)
        )
        self.before_dispatch(invalid, "INVALID_REQUEST")
        self.assertNotIn("private draft", invalid.text)
        response = await self.a.request("DELETE", self.thread, json=self.body(confirmId="wrong"))
        self.before_dispatch(response, "WRITE_REJECTED")
        self.assertFalse(self.calls("turn/start") or self.calls("thread/delete"))
