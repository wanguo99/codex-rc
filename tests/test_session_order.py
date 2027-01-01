"""Atomic, account-scoped ordering across two synthetic SSH targets."""

import asyncio
import json
from unittest.mock import patch

from catalog_fixture import CatalogFixture
from test_sessions import OTHER, T, metadata

from codex_rc.server.personal import personal_db

ORDER = "/api/v2/session-order"


def preferences(target):
    return f"/api/v2/targets/{target}/preferences"


def version(view):
    return dict(connectionEpoch=view["epoch"], scope=view["scope"], revision=view["revision"])


class SessionOrderTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.alpha, self.beta = self.ids
        self.repo = self.runtime.registry.repo
        self.views = {target: await self.read(target) for target in self.ids}
        for wire in self.wires.values():
            wire.indexed_created[OTHER] = metadata(OTHER, {"type": "notLoaded"})
            wire.calls.clear()

    async def read(self, target):
        response = await self.a.get(preferences(target))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def save_preferences(self, target, **updates):
        view = self.views[target]
        body = {**version(view), "data": {**view["data"], **updates}}
        response = await self.a.patch(preferences(target), json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.views[target] = response.json()
        self.assertEqual(await self.read(target), self.views[target])

    def request(self, *groups, pinned=False):
        return {
            "pinned": pinned,
            "targets": [
                {"targetId": target, **version(self.views[target]), "positions": positions}
                for target, positions in groups
            ],
        }

    def notifications(self):
        return {target: self.runtime.active[target].manager.preferences_revision for target in self.ids}

    def snapshot(self):
        with self.repo.db() as db:
            rows = db.execute("SELECT * FROM central_preferences ORDER BY target_id, account_scope")
            return [tuple(row) for row in rows], self.notifications()

    async def reject(self, request, status=409, *, client=None, **kwargs):
        before = self.snapshot()
        response = await (client or self.a).patch(ORDER, json=request, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(self.snapshot(), before)

    async def save(self, *groups, pinned=False):
        before = self.notifications()
        response = await self.a.patch(ORDER, json=self.request(*groups, pinned=pinned))
        self.assertEqual(response.status_code, 200, response.text)
        views = response.json()
        self.assertEqual([v["targetId"] for v in views], [t for t, _ in groups])
        for view in views:
            target = view["targetId"]
            self.assertEqual(view["revision"], self.views[target]["revision"] + 1)
            self.assertNotIn("manualRanks", view["data"])
            self.views[target] = view
            before[target] += 1
        self.assertEqual(self.notifications(), before)
        for target, view in self.views.items():
            self.assertEqual(await self.read(target), view)

    async def test_cross_target_duplicate_thread_ids_and_legacy_preferences(self):
        a, b = self.ids
        seen = {T: "a" * 24, OTHER: None}
        await self.save_preferences(a, seen=seen)
        await self.save_preferences(b, pins=[OTHER])
        for wire in self.wires.values():
            wire.calls.clear()
        await self.save((b, {T: 1}), (a, {T: 2, OTHER: 0}))
        self.assertEqual(self.views[a]["manualRanks"], {T: 2, OTHER: 0})
        self.assertEqual(self.views[b]["manualRanks"], {T: 1})
        self.assertEqual(self.views[a]["data"], dict(pins=[], manualOrder=[OTHER, T], seen=seen))
        self.assertEqual(self.views[b]["data"], dict(pins=[OTHER], manualOrder=[T], seen={}))
        for wire in self.wires.values():
            for method, params in wire.calls:
                if method == "thread/list":
                    self.assertTrue(params["currentAccountOnly"])
                    self.assertIs(params["archived"], False)
                self.assertFalse(method.startswith("turn/"))
                self.assertNotIn(method, {"thread/resume", "thread/start", "thread/settings/update"})
        await self.save_preferences(a, seen={T: "b" * 24})
        self.assertEqual(self.views[a]["manualRanks"], {T: 2, OTHER: 0})
        with self.repo.db() as db:
            for row in db.execute("SELECT target_id, data FROM central_preferences"):
                stored = json.loads(row["data"])
                self.assertEqual(stored["manualRanks"], self.views[row["target_id"]]["manualRanks"])

    async def test_filtered_cross_target_and_single_target_reuse_only_visible_slots(self):
        a, b = self.ids
        await self.save((a, {T: 0, OTHER: 1}), (b, {T: 2, OTHER: 3}))
        await self.save((a, {T: 1}), (b, {T: 0}))
        self.assertEqual(self.views[a]["manualRanks"], {T: 2, OTHER: 1})
        self.assertEqual(self.views[b]["manualRanks"], {T: 0, OTHER: 3})
        await self.save((a, {T: 0, OTHER: 1}))
        self.assertEqual(self.views[a]["manualRanks"], {T: 1, OTHER: 2})
        self.assertEqual(self.views[a]["data"]["manualOrder"], [T, OTHER])
        self.assertEqual(self.views[b]["manualRanks"], {T: 0, OTHER: 3})

    async def test_legacy_hidden_rows_keep_their_slot_and_new_ranks_are_unique_across_targets(self):
        a, b = self.ids
        hidden = "filtered-out"
        self.wires["alpha"].indexed_created[hidden] = metadata(hidden, {"type": "notLoaded"})
        await self.save_preferences(a, manualOrder=[T, hidden, OTHER])
        await self.save((a, {T: 1, OTHER: 0}), (b, {T: 2}))
        self.assertEqual(self.views[a]["data"]["manualOrder"], [OTHER, hidden, T])
        self.assertEqual(self.views[a]["manualRanks"], {T: 1, OTHER: 0})
        await self.save((a, {hidden: 0, OTHER: 1}))
        self.assertEqual(self.views[a]["manualRanks"], {T: 1, OTHER: 3, hidden: 0})
        self.assertEqual(self.views[b]["manualRanks"], {T: 2})

    async def test_pin_transition_forgets_only_the_moved_row_and_groups_cannot_mix(self):
        a, b = self.ids
        await self.save((a, {T: 0, OTHER: 1}), (b, {T: 2, OTHER: 3}))
        await self.save_preferences(a, pins=[T])
        self.assertEqual(self.views[a]["manualRanks"], {OTHER: 1})
        self.assertEqual((await self.read(b))["manualRanks"], {T: 2, OTHER: 3})
        for pinned in (True, False):
            await self.reject(self.request((a, {T: 1}), (b, {T: 0}), pinned=pinned))
        await self.save_preferences(b, pins=[T])
        await self.save((a, {T: 1}), (b, {T: 0}), pinned=True)
        self.assertLess(self.views[b]["manualRanks"][T], self.views[a]["manualRanks"][T])
        self.assertEqual(self.views[b]["manualRanks"][OTHER], 3)
        await self.save_preferences(a, pins=[])
        self.assertEqual(self.views[a]["manualRanks"], {OTHER: 1})
        self.assertEqual(await self.read(b), self.views[b])

    async def test_invalid_positions_and_client_supplied_ranks_rejected_before_catalog_lookup(self):
        a, b = self.ids
        invalid = [
            self.request(),
            self.request((a, {}), (b, {T: 0, OTHER: 1})),
            self.request((a, {T: 0})),
            self.request((a, {T: 0}), (a, {OTHER: 1})),
            self.request((a, {T: 0, OTHER: 1}), pinned=0),
            self.request((a, {f"row-{i}": i for i in range(2001)})),
            *(self.request((a, {T: 0}), (b, {T: index})) for index in (0, 2, -1, True, 1.0, "1")),
        ]
        for case, request in enumerate(invalid):
            with self.subTest(case=case):
                await self.reject(request, 422)
        body = {**version(self.views[a]), "data": {"manualRanks": {T: 1}}}
        self.assertEqual((await self.a.patch(preferences(a), json=body)).status_code, 422)
        self.assertFalse(any(m == "thread/list" for w in self.wires.values() for m, _ in w.calls))

    async def test_owner_device_epoch_scope_and_stale_second_revision_reject_entire_order(self):
        a, b = self.ids
        groups = (a, {T: 1}), (b, {T: 0})
        request = self.request(*groups)
        await self.reject(request, 404, client=self.b)
        await self.reject(request, 401, headers={"X-RC-Device": "wrong-device"})
        for change in (dict(connectionEpoch="old"), dict(scope=self.views[a]["scope"])):
            stale = self.request(*groups)
            stale["targets"][1].update(change)
            await self.reject(stale)
        await self.save_preferences(b, seen={T: None})
        await self.reject(request)
        self.runtime.active[b].manager.allowlist = frozenset({T})
        await self.reject(self.request(*groups))

    async def test_restricted_view_only_shows_allowed_rows_and_keeps_stored_order(self):
        a, b = self.ids
        await self.save((a, {T: 0, OTHER: 2}), (b, {T: 1}))
        await self.save_preferences(a, pins=[OTHER], seen={T: None, OTHER: None})
        before = self.snapshot()
        manager = self.runtime.active[a].manager
        manager.allowlist = frozenset({OTHER})
        limited = await self.read(a)
        self.assertFalse(limited["writable"])
        self.assertFalse(limited.get("manualRanks"))
        self.assertEqual(limited["data"], dict(pins=[OTHER], manualOrder=[OTHER], seen={OTHER: None}))
        manager.allowlist = frozenset({T})
        limited = await self.read(a)
        self.assertEqual(limited["manualRanks"], {T: 0})
        self.assertEqual(limited["data"], dict(pins=[], manualOrder=[T], seen={T: None}))
        self.assertEqual(self.snapshot(), before)
        manager.allowlist = frozenset()
        self.assertEqual(await self.read(a), self.views[a])

    async def test_first_pin_after_account_switch_cannot_clear_rank_using_cached_identity(self):
        a, b = self.ids
        await self.save((a, {T: 1}), (b, {T: 0}))
        view = self.views[a]
        self.assertEqual(view["manualRanks"], {T: 1})
        before = self.snapshot()
        # Keep the cached identity and let the ordinary pin write run without contention.
        self.wires["alpha"].account_id = "other-synthetic-account"
        body = {**version(view), "data": {**view["data"], "pins": [T]}}
        response = await self.a.patch(preferences(a), json=body)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.snapshot(), before)

    async def test_changed_native_account_cannot_reuse_saved_order(self):
        a, b = self.ids
        await self.save((a, {T: 0}), (b, {T: 1}))
        self.wires["beta"].account_id = "other-synthetic-account"
        entry = self.runtime.active[b]
        entry.usage.cache.clear()
        await self.reject(self.request((a, {T: 1}), (b, {T: 0})))
        self.assertFalse(entry.manager.connected)
        await self.reconnect_account(b, "other-synthetic-account")
        changed = await self.read(b)
        self.assertNotEqual(changed["epoch"], self.views[b]["epoch"])
        self.assertNotEqual(changed["scope"], self.views[b]["scope"])
        self.assertFalse(changed.get("manualRanks"))
        self.assertEqual(changed["data"]["manualOrder"], [])

    async def test_first_account_is_rechecked_after_other_target_catalog_read(self):
        a, b = self.ids
        rpc = self.runtime.active[b].rpc
        call = rpc.call

        async def switch_account(method, params, *args, **kwargs):
            result = await call(method, params, *args, **kwargs)
            if method == "thread/list" and params.get("includedThreadIds") == [OTHER]:
                self.wires["alpha"].account_id = "other-synthetic-account"
            return result

        with patch.object(rpc, "call", switch_account):
            await self.reject(self.request((a, {T: 1}), (b, {OTHER: 0})))
        self.assertEqual(self.wires["alpha"].account_id, "other-synthetic-account")

    async def test_unknown_ineligible_or_archived_history_is_rechecked_without_resume(self):
        a, b = self.ids
        wire = self.wires["beta"]
        await self.save((a, {T: 0}), (b, {OTHER: 1}))
        wire.archived.add(OTHER)
        wire.indexed_created["child"] = dict(metadata("child"), parentThreadId=T)
        wire.indexed_created["temporary"] = dict(metadata("temporary"), ephemeral=True)
        for ident in ("missing", "child", "temporary", OTHER):
            with self.subTest(ident=ident):
                await self.reject(self.request((a, {T: 1}), (b, {ident: 0})))
        wire.fail_catalog = True
        await self.reject(self.request((a, {T: 1}), (b, {"unavailable": 0})), 503)
        self.assertFalse(any(m == "thread/resume" for m, _ in wire.calls))

    async def test_failure_during_second_insert_rolls_back_first_and_publishes_nothing(self):
        with self.repo.db(write=True) as db:
            db.execute("""
                CREATE TRIGGER fail_second_order AFTER INSERT ON central_preferences
                WHEN (SELECT COUNT(*) FROM central_preferences) > 1
                BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END
            """)
        await self.reject(self.request((self.alpha, {T: 1}), (self.beta, {T: 0})), 503)

    async def reorder_during_personal_lock(self, change=None):
        body = self.request((self.alpha, {T: 1}), (self.beta, {T: 0}))
        before = self.snapshot()
        checking = asyncio.Event()
        loop = asyncio.get_running_loop()

        def observe(*args, **kwargs):
            loop.call_soon_threadsafe(checking.set)
            return personal_db(*args, **kwargs)

        with patch("codex_rc.server.session_order.personal_db", observe):
            async with asyncio.TaskGroup() as tasks:
                with personal_db(self.repo.path) as blocker:
                    blocker.execute("BEGIN EXCLUSIVE")
                    request = tasks.create_task(self.a.patch(ORDER, json=body))
                    await asyncio.wait_for(checking.wait(), 3)
                    if change:
                        change()
                    else:
                        # Hold past the old 25 + 50 ms retry budget, measured
                        # from the first storage check, not from the HTTP call.
                        await asyncio.sleep(0.15)
                    self.assertEqual(self.snapshot(), before)
        for wire in self.wires.values():
            reads = [params["includedThreadIds"] for method, params in wire.calls if method == "thread/list"]
            self.assertEqual(reads, [[T]])
        return request.result()

    async def test_short_personal_lock_commits_and_notifies_each_target_once(self):
        response = await self.reorder_during_personal_lock()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.notifications(), {self.alpha: 1, self.beta: 1})
        for view, target, rank in zip(response.json(), self.ids, (1, 0), strict=True):
            self.assertEqual(view["revision"], 1)
            self.assertEqual(view["manualRanks"], {T: rank})
            self.assertEqual(await self.read(target), view)

    async def test_account_switch_during_personal_lock_rejects_both_targets(self):
        before = self.snapshot()

        def switch_account():
            self.wires["beta"].account_id = "other-synthetic-account"

        response = await self.reorder_during_personal_lock(switch_account)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.snapshot(), before)

    async def test_revocation_during_personal_lock_rejects_both_targets(self):
        before = self.snapshot()

        def revoke():
            with self.repo.db() as db:
                approval = self.runtime.registry.owned(db, self.identity, self.beta)["id"]
            self.runtime.registry.revoke(approval)

        response = await self.reorder_during_personal_lock(revoke)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.snapshot(), before)

    async def test_simultaneous_reorders_have_only_one_winner(self):
        a, b = self.ids
        responses = await asyncio.gather(
            self.a.patch(ORDER, json=self.request((a, {T: 0}), (b, {T: 1}))),
            self.a.patch(ORDER, json=self.request((b, {T: 0}), (a, {T: 1}))),
        )
        self.assertCountEqual([r.status_code for r in responses], [200, 409])
        for view in next(r.json() for r in responses if r.status_code == 200):
            self.assertEqual(view, await self.read(view["targetId"]))
            self.assertEqual(view["revision"], 1)
        self.assertEqual(self.notifications(), {a: 1, b: 1})

    async def test_deletion_intent_blocks_reordering_already_ranked_thread(self):
        a, b = self.ids
        await self.save((a, {T: 0}), (b, {T: 1}))
        view = self.views[b]
        with personal_db(self.repo.path) as db:
            db.execute(
                "INSERT INTO thread_deletions VALUES (?,?,?,?,?,?,1)",
                (b, view["scope"], T, self.identity.workspace_id, self.identity.user_id, view["epoch"]),
            )
        await self.reject(self.request((a, {T: 1}), (b, {T: 0})))

    async def test_native_deletion_cleans_only_matching_target_even_for_rank_only_reference(self):
        a, b = self.ids
        await self.save((a, {T: 0, OTHER: 1}), (b, {T: 2, OTHER: 3}))
        await self.save_preferences(a, manualOrder=[])
        self.assertEqual(self.views[a]["manualRanks"], {T: 0, OTHER: 1})
        self.runtime.active[a].manager.on_thread_deleted(T)
        await self.runtime.thread_cleanup.drain()
        cleaned = await self.read(a)
        self.assertEqual(cleaned["manualRanks"], {OTHER: 1})
        self.assertEqual(cleaned["revision"], self.views[a]["revision"] + 1)
        self.assertEqual(await self.read(b), self.views[b])
