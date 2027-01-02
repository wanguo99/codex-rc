"""Synthetic session-order and first-pin checks for W09-243 through W09-250.

Run with PYTHONPATH=backend:tests:docs/web-feature-inventory/tests .venv/bin/python -B scripts/frontend_acceptance/catalog_order.py.
"""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from codex_rc.server import preferences, session_order
from codex_rc.server.personal import personal_db
from proof_order import OrderLimits
from test_session_order import ORDER, preferences as preferences_path, version
from test_sessions import OTHER, T, metadata


class OrderAndPin(OrderLimits):
    async def test_W09_243_permutation_at_both_limits(self):
        await self.test_invalid_positions_and_client_supplied_ranks_rejected_before_catalog_lookup()
        await self.test_target_count_boundary()
        await self.test_server_assigns_ranks()
        positions = {f"row-{i}": i for i in range(2000)}
        request = self.request((self.alpha, positions))
        model = session_order.SessionOrderWrite.model_validate(request)
        self.assertEqual(len(model.targets[0].positions), 2000)
        positions["overflow"] = 2000
        await self.reject(request, 422)
        self.assertFalse(any(m == "thread/list" for w in self.wires.values() for m, _ in w.calls))

    async def test_W09_244_tier_and_rank_capacity(self):
        await self.test_pin_transition_forgets_only_the_moved_row_and_groups_cannot_mix()
        await self.seed(self.beta, manualRanks={f"hidden-{i}": i for i in range(2000)})
        await self.reject_full()
        await self.seed(self.beta, manualOrder=[f"hidden-{i}" for i in range(2000)])
        await self.reject_full()
        await self.seed(self.beta, manualRanks={OTHER: 2**53 - 2})
        await self.reject_full()
        self.assertNotIn(T, self.views[self.beta]["manualRanks"])

    async def test_W09_245_membership_is_chunked_and_never_resumed(self):
        wire = self.wires["alpha"]
        ids = [f"row-{i}" for i in range(101)]
        wire.indexed_created.update({key: metadata(key, {"type": "notLoaded"}) for key in ids})
        await self.save((self.alpha, dict(zip(ids, range(101), strict=True))))
        lookups = [p for method, p in wire.calls if method == "thread/list"]
        self.assertEqual([p["includedThreadIds"] for p in lookups], [ids[:100], ids[100:]])
        self.assertTrue(
            all(p["currentAccountOnly"] and p["useStateDbOnly"] and not p["archived"] for p in lookups)
        )
        wire.archived.add(ids[-1])
        await self.reject(self.request((self.alpha, {ids[0]: 1, ids[-1]: 0})))
        self.assertFalse(any(m == "thread/resume" or m.startswith("turn/") for m, _ in wire.calls))

    async def test_W09_246_last_target_cannot_leave_a_partial_order(self):
        # A change of the first native account while the second catalog is read
        # must invalidate the entire write, including both revision notifications.
        before = self.snapshot()
        await self.test_first_account_is_rechecked_after_other_target_catalog_read()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(
            [sum(m == "thread/list" for m, _ in wire.calls) for wire in self.wires.values()], [1, 1]
        )

    async def contend(self, module, path, body, *, during=None, release=True):
        delays = []
        # A real private SQLite lock causes the two collisions. Only the local
        # delayed rechecks advance virtually, leaving the ASGI event loop alone.
        with personal_db(self.repo.path) as blocker:
            blocker.execute("BEGIN EXCLUSIVE")

            async def advance(delay):
                delays.append(delay)
                with self.repo.db(write=True) as db:
                    self.assertIsNone(db.execute("SELECT 1 FROM central_preferences").fetchone())
                if during:
                    during()
                if release and len(delays) == 2:
                    blocker.rollback()
                await asyncio.sleep(0)

            clock = SimpleNamespace(**vars(asyncio))
            clock.sleep = advance
            with patch.object(module, "asyncio", clock):
                response = await self.a.patch(path, json=body)
        return response, delays

    async def test_W09_247_retries_only_the_storage_check(self):
        body = self.request((self.alpha, {T: 1}), (self.beta, {T: 0}))
        response, delays = await self.contend(session_order, ORDER, body)
        self.assertEqual(delays, [0.05, 0.2])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.notifications(), {self.alpha: 1, self.beta: 1})
        for view, name, target, rank in zip(
            response.json(), ("alpha", "beta"), self.ids, (1, 0), strict=True
        ):
            self.assertEqual(view["revision"], 1)
            self.assertEqual(view["manualRanks"], {T: rank})
            self.assertEqual(view, await self.read(target))
            reads = [p["includedThreadIds"] for m, p in self.wires[name].calls if m == "thread/list"]
            self.assertEqual(reads, [[T]])

    async def test_W09_248_hidden_and_offline_slots_survive(self):
        hidden = "hidden-row"
        disconnected = "offline-row"
        await self.seed(self.alpha, manualOrder=[T, hidden], manualRanks={T: 2, hidden: 7})
        await self.seed(self.beta, manualOrder=[disconnected], manualRanks={disconnected: 43})
        before = self.views[self.beta]
        body = self.request((self.alpha, {OTHER: 0, T: 1}))
        with patch.object(self.runtime.active[self.beta], "online", False):
            response = await self.a.patch(ORDER, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(disconnected, response.text)
        self.assertEqual(await self.read(self.beta), before)
        [view] = response.json()
        self.assertEqual(view["manualRanks"], {OTHER: 2, hidden: 7, T: 44})
        self.assertEqual(view["data"]["manualOrder"], [OTHER, hidden, T])

    async def first_pin(self, **kwargs):
        body = {**version(self.views[self.alpha]), "data": {"pins": [T]}}
        return await self.contend(preferences, preferences_path(self.alpha), body, **kwargs)

    async def test_W09_249_delayed_pin_commits_once(self):
        before = self.snapshot()
        refused, delays = await self.first_pin(release=False)
        self.assertEqual((refused.status_code, delays), (503, [0.05, 0.2]))
        self.assertEqual(self.snapshot(), before)
        self.wires["alpha"].calls.clear()
        response, delays = await self.first_pin()
        self.assertEqual(delays, [0.05, 0.2])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revision"], 1)
        self.assertEqual(response.json()["data"]["pins"], [T])
        self.assertEqual(response.json(), await self.read(self.alpha))
        self.assertEqual(self.notifications(), {self.alpha: 1, self.beta: 0})
        reads = [p["archived"] for m, p in self.wires["alpha"].calls if m == "thread/list"]
        self.assertEqual(reads, [False, True])

    async def test_W09_250_epoch_change_cancels_delayed_pin(self):
        manager = self.runtime.active[self.alpha].manager
        before = self.snapshot()
        with patch.object(manager, "epoch", manager.epoch):
            response, delays = await self.first_pin(during=lambda: setattr(manager, "epoch", "renewed"))
        self.assertEqual(delays, [0.05])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(await self.read(self.alpha), self.views[self.alpha])

        # A peer committed revision one during a distinct delayed attempt.
        def supersede():
            with self.repo.db(write=True) as db:
                db.execute(
                    "INSERT INTO central_preferences VALUES (?,?,?,?,1,'{}')",
                    (
                        self.alpha,
                        self.identity.workspace_id,
                        self.identity.user_id,
                        self.views[self.alpha]["scope"],
                    ),
                )

        response, delays = await self.first_pin(during=supersede)
        self.assertEqual((response.status_code, delays), (409, [0.05]))
        current = await self.read(self.alpha)
        self.assertEqual((current["revision"], current["data"]["pins"]), (1, []))
        self.assertEqual(self.notifications(), before[1])


if __name__ == "__main__":
    suite = unittest.TestSuite(
        OrderAndPin(name) for name in sorted(vars(OrderAndPin)) if name.startswith("test_W09_")
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful() or result.testsRun != 8)
