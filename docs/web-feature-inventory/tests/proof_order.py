"""Exercise the Web order endpoint at the two persisted limits, using only CatalogFixture."""

import json

from test_session_order import ORDER, SessionOrderTests
from test_sessions import OTHER, T

from codex_rc.server.session_order import SessionOrderWrite
from codex_rc.server.thread_preferences import MAX_MANUAL_ORDER, MAX_MANUAL_RANK


class OrderLimits(SessionOrderTests):
    async def seed(self, target, **fields):
        # CatalogFixture creates a new SQLite database and two synthetic targets per test.
        await self.save_preferences(target, seen={T: None})
        with self.repo.db(write=True) as db:
            changed = db.execute(
                "UPDATE central_preferences SET data=? WHERE target_id=?",
                (json.dumps(fields), target),
            )
            self.assertEqual(changed.rowcount, 1)
        self.views[target] = await self.read(target)

    async def reject_full(self):
        before = self.snapshot()
        request = self.request((self.alpha, {T: 0}), (self.beta, {T: 1}))
        reply = await self.a.patch(ORDER, json=request)
        self.assertEqual(reply.status_code, 409, reply.text)
        self.assertIn("已超出会话手动排序上限", reply.text)
        self.assertEqual(self.snapshot(), before)

    async def test_persisted_rank_keys(self):
        ranks = {f"hidden-{i}": i for i in range(MAX_MANUAL_ORDER)}
        await self.seed(self.beta, manualRanks=ranks)
        self.assertEqual(len(self.views[self.beta]["manualRanks"]), 2000)
        await self.reject_full()

    async def test_persisted_legacy_order(self):
        hidden = [f"hidden-{i}" for i in range(MAX_MANUAL_ORDER)]
        await self.seed(self.beta, manualOrder=hidden)
        self.assertEqual(len(self.views[self.beta]["data"]["manualOrder"]), 2000)
        await self.reject_full()

    async def test_insufficient_safe_integer_slots(self):
        await self.seed(self.beta, manualRanks={OTHER: MAX_MANUAL_RANK - 1})
        await self.reject_full()

    async def test_last_safe_slot_and_reuse(self):
        await self.seed(self.alpha, manualRanks={T: MAX_MANUAL_RANK - 1})
        await self.save((self.alpha, {T: 0}), (self.beta, {T: 1}))
        self.assertEqual(self.views[self.beta]["manualRanks"][T], 2**53 - 1)
        await self.save((self.alpha, {T: 1}), (self.beta, {T: 0}))
        self.assertEqual(self.views[self.alpha]["manualRanks"][T], 2**53 - 1)
        self.assertEqual(self.views[self.beta]["manualRanks"][T], 2**53 - 2)

    async def test_full_existing_set_can_be_reordered(self):
        hidden = [f"hidden-{i}" for i in range(MAX_MANUAL_ORDER - 1)]
        ordered = [*hidden, T]
        ranks = {key: i for i, key in enumerate(ordered)}
        await self.seed(self.beta, manualOrder=ordered, manualRanks=ranks)
        await self.save((self.alpha, {T: 0}), (self.beta, {T: 1}))
        self.assertEqual(self.views[self.beta]["data"]["manualOrder"], ordered)
        self.assertEqual(self.views[self.beta]["manualRanks"], {**ranks, T: 2000})
        self.assertEqual(self.views[self.alpha]["manualRanks"], {T: 1999})

    async def test_target_count_boundary(self):
        request = self.request((self.alpha, {T: 0}))
        item = request["targets"][0]
        request["targets"] = [dict(item, targetId=f"row-device-{i}", positions={T: i}) for i in range(128)]
        self.assertEqual(len(SessionOrderWrite.model_validate(request).targets), 128)
        request["targets"].append(dict(item, targetId="row-device-128", positions={T: 128}))
        await self.reject(request, 422)
        self.assertFalse(any(m == "thread/list" for w in self.wires.values() for m, _ in w.calls))

    async def test_server_assigns_ranks(self):
        request = self.request((self.alpha, {T: 0}), (self.beta, {T: 1}))
        request["targets"][0]["manualRanks"] = {T: 1}
        await self.reject(request, 422)
        self.assertFalse(any(m == "thread/list" for w in self.wires.values() for m, _ in w.calls))
