"""A batch reserves all child IDs before the first synthetic dispatch."""

import asyncio
from unittest.mock import patch
from uuid import uuid4

from codex_rc.central.operation_batches import BatchLedger
from codex_rc.central.operation_journal import CentralOperations
from codex_rc.central.repository import CentralRepository
from codex_rc.recovery import compare_history
from test_commercial_writes_receipts import WriteFixture
from test_sessions import OTHER, T, metadata


class DeletePreflightTests(WriteFixture):
    async def test_invalid_catalog_or_loaded_pages_never_prove_zero_references(self):
        original = self.entry.rpc.call
        self.wire.fail_delete = {"code": -32601, "message": "synthetic refusal"}
        self.wire.relationships[OTHER] = metadata(OTHER)

        async def damaged(method, params, **kwargs):
            result = await original(method, params, **kwargs)
            if (
                (source == "loaded" and method == "thread/loaded/list")
                or (source == "child" and method == "thread/read" and params["threadId"] == OTHER)
                or (method == "thread/list" and source in params)
            ):
                return invalid
            return result

        for source, invalid in (
            ("loaded", {}),
            ("loaded", {"data": [], "nextCursor": 0}),
            ("loaded", {"data": [""]}),
            ("ancestorThreadId", {}),
            ("attachedToThreadId", {"data": [], "nextCursor": False}),
            ("attachedToThreadId", {"data": [{}]}),
            ("child", {"thread": {"id": OTHER}}),
            ("child", {"thread": dict(metadata(OTHER), forkedFromId=["broken"])}),
            ("child", {"thread": dict(metadata(OTHER), status={"type": "idle", "activeFlags": {}})}),
        ):
            with self.subTest(source=source, invalid=invalid), patch.object(self.entry.rpc, "call", damaged):
                result = await self.a.request("DELETE", self.thread, json=self.body(confirmId=T))
                self.assertEqual(result.json()["state"], "rejected", result.text)
                self.assertEqual(
                    result.json()["deleteBlock"], {"reason": "unverifiable", "activeReferenceCount": None}
                )
        self.assertFalse(self.calls("thread/delete"))
        self.assertFalse(self.calls("turn/interrupt"))

    async def test_invalid_second_page_blocks_batch_delete_and_retry(self):
        original = self.entry.rpc.call

        async def incomplete(method, params, **kwargs):
            if method == "thread/loaded/list":
                return {} if params.get("cursor") else {"data": [], "nextCursor": "more"}
            return await original(method, params, **kwargs)

        body = {
            "batchId": str(uuid4()),
            "connectionEpoch": self.epoch,
            "action": "delete",
            "confirmed": True,
            "items": [{"operationId": str(uuid4()), "threadId": T}],
        }
        with patch.object(self.entry.rpc, "call", incomplete):
            response = await self.a.post(self.base + "/batch", json=body)
        item = response.json()["items"][0]
        self.assertEqual(item["state"], "rejected", response.text)
        self.assertEqual(item["deleteBlock"], {"reason": "unverifiable", "activeReferenceCount": None})
        self.assertEqual((await self.a.post(self.base + "/batch", json=body)).json(), response.json())
        self.assertFalse(self.calls("thread/delete"))


class BatchTests(WriteFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.wire.relationships[OTHER] = metadata(OTHER)
        self.payload = {
            "batchId": str(uuid4()),
            "connectionEpoch": self.epoch,
            "action": "archive",
            "confirmed": True,
            "items": [{"operationId": str(uuid4()), "threadId": t} for t in (T, OTHER)],
        }
        self.path = self.base + "/batch"
        self.receipt = self.base + "/batches/" + self.payload["batchId"]

    def post(self, **overrides):
        return self.a.post(self.path, json={**self.payload, **overrides})

    def states(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["batchId"], self.payload["batchId"])
        self.assertEqual(
            (data["epoch"], data["action"], data["targetId"]), (self.epoch, "archive", self.target)
        )
        self.assertEqual(
            [r["operationId"] for r in data["items"]], [r["operationId"] for r in self.payload["items"]]
        )
        return [r["state"] for r in data["items"]]

    async def assert_stable(self, first, expected, calls):
        self.assertEqual(self.states(first), expected)
        self.assertEqual(len(self.calls("thread/archive")), calls)
        for _ in range(2):
            self.assertEqual((await self.post()).json(), first.json())
            self.assertEqual(len(self.calls("thread/archive")), calls)
        self.assertEqual((await self.a.get(self.receipt)).json(), first.json())

    async def test_confirmed_batch_retries_are_read_only_and_isolated(self):
        await self.assert_stable(await self.post(), ["confirmed", "confirmed"], 2)
        self.assertEqual((await self.b.get(self.receipt)).status_code, 404)
        self.assertEqual((await self.a.get(self.receipt.replace(self.target, self.ids[1]))).status_code, 404)
        self.wire.account_id = "unrelated-account"
        denied = await self.a.get(self.receipt)
        self.assertEqual(denied.status_code, 404)
        self.assertNotIn(OTHER, denied.text)

    async def test_timeout_before_second_member_stays_skipped_after_restart(self):
        with patch("codex_rc.central.controls.monotonic", side_effect=[0, 1, 46]):
            first = await self.post()
        CentralOperations(self.runtime.registry, b"d" * 32)
        await self.assert_stable(first, ["confirmed", "skipped"], 1)
        hidden = self.record_path(self.payload["items"][1])
        self.assertEqual((await self.a.get(hidden)).status_code, 404)

    async def test_new_account_cannot_probe_batch_or_single_reserved_ids(self):
        standalone = self.body(name="synthetic")
        self.assertEqual((await self.a.post(self.thread + "/rename", json=standalone)).status_code, 200)
        with patch("codex_rc.central.controls.monotonic", side_effect=[0, 46]):
            self.assertEqual(self.states(await self.post()), ["skipped", "skipped"])
        await self.a.post(self.base + "/disconnect")
        connected = await self.a.post(
            self.base + "/connect",
            json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
        )
        self.assertEqual(connected.status_code, 202)
        async with asyncio.timeout(4):
            while not self.runtime.active[self.target].online:
                await asyncio.sleep(0.01)
        epoch = self.runtime.active[self.target].manager.epoch
        self.wire = self.wires["alpha"]
        self.wire.account_id = "different-synthetic-account"
        first = self.payload["items"][0]["operationId"]
        for ident in (self.payload["batchId"], first, standalone["operationId"]):
            single = await self.a.post(
                self.thread + "/archive", json=self.body(operationId=ident, connectionEpoch=epoch)
            )
            another = await self.post(
                batchId=str(uuid4()), connectionEpoch=epoch, items=[{"threadId": T, "operationId": ident}]
            )
            for result in (single, another):
                self.assertEqual(result.status_code, 404, result.text)
                self.assertNotIn(ident, result.text)
                self.assertNotIn(T, result.text)
        self.assertFalse(self.calls("thread/archive"))

    async def test_conflict_with_live_rename_preserves_rejection_and_skip(self):
        original = self.entry.rpc.call
        entered, done = asyncio.Event(), asyncio.Event()

        async def pause(method, *args, **kwargs):
            if method == "thread/name/set":
                entered.set()
                await done.wait()
            return await original(method, *args, **kwargs)

        with patch.object(self.entry.rpc, "call", pause):
            rename = asyncio.create_task(
                self.a.post(self.thread + "/rename", json=self.body(name="synthetic"))
            )
            try:
                await asyncio.wait_for(entered.wait(), 3)
                first = await self.post()
            finally:
                done.set()
                self.assertEqual((await rename).json()["state"], "confirmed")
        await self.assert_stable(first, ["rejected", "skipped"], 0)

    async def test_write_then_private_404_preserves_unstarted_sibling(self):
        identity = await self.entry.usage.account_identity()
        with patch.object(
            self.entry.usage, "account_identity", side_effect=[identity, identity, TimeoutError()]
        ):
            response = await self.post()
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()["nextAction"], "reconcile")
        await self.assert_stable(await self.a.get(self.receipt), ["confirmed", "skipped"], 1)

    async def test_concurrent_duplicate_only_observes_pending_then_confirmed(self):
        original = self.entry.rpc.call
        entered, done = asyncio.Event(), asyncio.Event()

        async def pause(method, *args, **kwargs):
            if method == "thread/archive":
                entered.set()
                await done.wait()
            return await original(method, *args, **kwargs)

        with patch.object(self.entry.rpc, "call", pause):
            first = asyncio.create_task(self.post())
            try:
                await asyncio.wait_for(entered.wait(), 3)
                progress = await asyncio.wait_for(self.post(), 3)
                self.assertEqual(self.states(progress), ["submitting", "pending"])
                self.assertEqual((await self.a.get(self.receipt)).json(), progress.json())
            finally:
                done.set()
                result = await first
        await self.assert_stable(result, ["confirmed", "confirmed"], 2)

    async def test_id_reuse_action_order_and_membership_are_immutable(self):
        with patch("codex_rc.central.controls.monotonic", side_effect=[0, 1, 46]):
            first = await self.post()
        self.assertEqual(self.states(first), ["confirmed", "skipped"])
        items = self.payload["items"]
        for changes in (
            {"action": "delete"},
            {"items": list(reversed(items))},
            {"items": [items[0]]},
            {"items": [items[0], {**items[1], "operationId": str(uuid4())}]},
            {"batchId": str(uuid4())},
        ):
            conflict = await self.post(**changes)
            self.assertEqual(conflict.status_code, 409, conflict.text)
            self.assertEqual(conflict.json()["nextAction"], "reconcile")
        for item in items:
            single = await self.a.post(
                self.base + "/threads/" + item["threadId"] + "/archive",
                json=self.body(operationId=item["operationId"]),
            )
            self.assertEqual(single.status_code, 409, single.text)
        self.assertEqual(len(self.calls("thread/archive")), 1)
        self.assertFalse(self.calls("thread/delete"))

    async def test_invalid_batch_has_positive_refusal_evidence_and_no_reservation(self):
        old_page = {k: v for k, v in self.payload.items() if k != "batchId"}
        self.before_dispatch(await self.a.post(self.path, json=old_page), "BATCH_ID_REQUIRED")
        items = self.payload["items"]
        for changes, code in (
            ({"confirmed": False}, "INVALID_REQUEST"),
            ({"confirmed": 1}, "INVALID_REQUEST"),
            ({"items": [items[0], items[0]]}, "WRITE_REJECTED"),
            ({"items": [{**items[0], "archived": True}]}, "WRITE_REJECTED"),
            ({"items": [{**items[0], "operationId": self.payload["batchId"]}]}, "WRITE_REJECTED"),
        ):
            self.before_dispatch(await self.post(**changes), code)
        self.assertFalse(self.calls("thread/archive"))
        self.assertEqual((await self.a.get(self.receipt)).status_code, 404)
        await self.assert_stable(await self.post(), ["confirmed", "confirmed"], 2)

    async def test_stale_batch_refused_only_after_checking_all_ids(self):
        self.before_dispatch(await self.post(connectionEpoch="previous"), "STALE_SCOPE", 409)
        self.assertEqual((await self.a.get(self.receipt)).status_code, 404)
        self.assertFalse(self.calls("thread/archive"))

        # A new batch ID cannot turn a reserved member into a definite refusal.
        with patch("codex_rc.central.controls.monotonic", side_effect=[0, 46]):
            self.assertEqual(self.states(await self.post()), ["skipped", "skipped"])
        for existing in ({}, {"batchId": str(uuid4())}):
            conflict = await self.post(connectionEpoch="previous", **existing)
            self.assertEqual(conflict.status_code, 409, conflict.text)
            self.assertEqual(conflict.json()["phase"], "unverified")
            self.assertEqual(conflict.json()["nextAction"], "reconcile")
        self.assertFalse(self.calls("thread/archive"))

    async def test_unfinished_manifest_is_never_resumed_on_restart(self):
        # Simulate process loss at the deadline, before final cleanup.
        with (
            patch.object(BatchLedger, "close", return_value=None),
            patch("codex_rc.central.controls.monotonic", side_effect=[0, 46]),
        ):
            self.assertEqual(self.states(await self.post()), ["pending", "pending"])
        CentralOperations(self.runtime.registry, b"d" * 32)
        await self.assert_stable(await self.a.get(self.receipt), ["skipped", "skipped"], 0)

    async def test_failed_second_insert_rolls_back_entire_manifest(self):
        with self.repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fail_reservation BEFORE INSERT ON central_batch_members
                       WHEN NEW.position=1 BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        response = await self.post()
        self.assertEqual(response.status_code, 503)
        with self.repo.db() as db:
            for table in ("central_operations", "central_batches", "central_batch_members"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.assertFalse(self.calls("thread/archive"))

    async def test_recovery_detects_lost_skip_with_no_operation_row(self):
        with patch("codex_rc.central.controls.monotonic", side_effect=[0, 1, 46]):
            self.assertEqual(self.states(await self.post()), ["confirmed", "skipped"])
        recovered = CentralRepository(self.repo.path.with_name("batch-recovery.sqlite3"))
        with self.repo.db() as src, recovered.db() as dst:
            src.backup(dst)
        with self.repo.db() as src, recovered.db(write=True) as dst:
            conflicts = []
            compare_history(src, dst, conflicts)
            self.assertNotIn("central_batch_members", conflicts)
            dst.execute("UPDATE central_batch_members SET decision='pending' WHERE decision='skipped'")
            compare_history(src, dst, conflicts)
            self.assertIn("central_batch_members", conflicts)
