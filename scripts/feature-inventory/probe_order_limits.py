"""Probe order boundaries via the in-process ASGI app and two synthetic App Servers."""

import json
import logging
import unittest
from unittest.mock import patch

from codex_rc.server.thread_preferences import StoredPreferences
from test_session_order import ORDER, SessionOrderTests
from test_sessions import OTHER, T, metadata

LIMIT = "已超出会话手动排序上限。"
MAX_SAFE = 2**53 - 1


class OrderLimits(SessionOrderTests):
    async def seed(self, **fields):
        """Install a valid but mostly hidden record under the second fixture account."""
        view = self.views[self.beta]
        record = StoredPreferences(**fields)
        with self.repo.db(write=True) as db:
            db.execute(
                """INSERT INTO central_preferences
                   (target_id,workspace_id,user_id,account_scope,revision,data)
                   VALUES (?,?,?,?,?,?)""",
                (
                    self.beta,
                    self.identity.workspace_id,
                    self.identity.user_id,
                    view["scope"],
                    1,
                    record.model_dump_json(),
                ),
            )
        self.views[self.beta] = await self.read(self.beta)
        self.assertEqual(self.views[self.beta]["revision"], 1)

    async def blocked(self, *groups, code="HTTP_409", detail=LIMIT, status=409):
        before = self.snapshot()
        managers = [self.runtime.active[target].manager for target in self.ids]
        # Track every manager wake as well as the preference counters in snapshot().
        wakes = [manager.revision for manager in managers]
        response = await self.a.patch(ORDER, json=self.request(*groups))
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json()["code"], code)
        if detail is not None:
            self.assertEqual(response.json()["detail"], detail)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual([manager.revision for manager in managers], wakes)
        self.status = response.status_code

    async def test_before_read(self):
        # No native calls for either target if one is already unavailable.
        with patch.object(self.runtime.active[self.beta], "online", False):
            await self.blocked((self.alpha, {T: 1}), (self.beta, {T: 0}), detail="请先连接此运行环境。")
        self.assertTrue(all(not w.calls for w in self.wires.values()))

    async def test_during_read(self):
        rpc = self.runtime.active[self.beta].rpc
        call = rpc.call
        calls = []

        async def interrupted(method, *args, **kwargs):
            if method == "thread/list":
                calls.append(method)
                raise ConnectionError("synthetic catalog read")
            return await call(method, *args, **kwargs)

        with patch.object(rpc, "call", interrupted):
            await self.blocked(
                (self.alpha, {T: 1}),
                (self.beta, {T: 0}),
                status=503,
                code="TARGET_READ_UNAVAILABLE",
                detail=None,
            )
        self.assertEqual(calls, ["thread/list"])

    async def test_cached_scope(self):
        await self.save((self.alpha, {T: 0}), (self.beta, {T: 1}))
        wire = self.wires["beta"]
        wire.calls.clear()
        # Leave the ordinary read cache populated and change the simulated account.
        wire.account_id = "changed-fixture-account"
        await self.blocked(
            (self.alpha, {T: 1}), (self.beta, {T: 0}), code="STALE_SCOPE", detail="账户作用域已变化。"
        )
        self.assertEqual([m for m, _ in wire.calls], ["thread/list", "account/read"])
        current = await self.read(self.beta)
        self.assertNotEqual(current["scope"], self.views[self.beta]["scope"])
        self.assertFalse(current.get("manualRanks"))
        self.assertEqual(current["data"]["manualOrder"], [])

    async def test_legacy_slot(self):
        hidden = "filtered-out"
        self.wires["beta"].indexed_created[hidden] = metadata(hidden, {"type": "notLoaded"})
        await self.save_preferences(self.beta, manualOrder=[T, hidden])
        await self.save((self.beta, {T: 1, OTHER: 0}))
        item = await self.read(self.beta)
        self.assertEqual(item["manualRanks"], {OTHER: 0, T: 1})
        self.assertEqual(item["data"]["manualOrder"], [OTHER, hidden, T])
        self.status = 200

    async def hidden_limit(self, key):
        hidden = [f"hidden-{i}" for i in range(1999)]
        values = {name: i for i, name in enumerate(hidden)} if key == "manualRanks" else hidden
        await self.seed(**{key: values})
        await self.save((self.alpha, {T: 0}), (self.beta, {T: 1}))
        view = self.views[self.beta]
        saved = view[key] if key == "manualRanks" else view["data"][key]
        self.assertEqual(len(saved), 2000)
        self.assertEqual(set(saved), set(hidden) | {T})
        # A different visible row is legal in the catalog. The first one now counts as hidden.
        self.wires["beta"].calls.clear()
        await self.blocked((self.alpha, {T: 1}), (self.beta, {OTHER: 0}))
        self.assertFalse(any(method == "thread/list" for method, _ in self.wires["beta"].calls))

    async def test_hidden_order(self):
        await self.hidden_limit("manualOrder")

    async def test_hidden_ranks(self):
        await self.hidden_limit("manualRanks")

    async def check_last_observation(self, *, signed_out):
        await self.save((self.alpha, {T: 0}), (self.beta, {T: 1}))
        first, last = self.wires["alpha"], self.wires["beta"]
        first.calls.clear()
        last.calls.clear()
        usage = self.runtime.active[self.alpha].usage
        original = usage.observed_account_scope()
        self.assertIsNotNone(original)
        send = last.send
        observations = []

        async def before_last_reply(raw):
            # Only the fixture transport is delayed. Let the real account reader record
            # a newer observation after alpha's own fresh check and before beta replies.
            if json.loads(raw).get("method") == "account/read" and any(
                method == "thread/list" for method, _ in last.calls
            ):
                observations.append([method for method, _ in first.calls])
                if signed_out:
                    first.account_type = None
                else:
                    first.account_id = "changed-fixture-account"
                await usage.account_identity(fresh=True, allow_accountless=True)
            await send(raw)

        with patch.object(last, "send", before_last_reply):
            await self.blocked(
                (self.alpha, {T: 1}),
                (self.beta, {T: 0}),
                code="STALE_SCOPE",
                detail="账户作用域已变化。",
            )
        self.assertEqual(observations, [["thread/list", "account/read"]])
        self.assertEqual(
            [method for method, _ in first.calls], ["thread/list", "account/read", "account/read"]
        )
        self.assertEqual([method for method, _ in last.calls], ["thread/list", "account/read"])
        observed = usage.observed_account_scope()
        self.assertEqual(observed is None, signed_out)
        self.assertNotEqual(original, observed)

    async def test_last_observation(self):
        await self.check_last_observation(signed_out=False)

    async def test_last_signed_out(self):
        await self.check_last_observation(signed_out=True)

    async def test_rank_overflow(self):
        # The greatest existing slot belongs to a target omitted from this first request.
        await self.seed(manualRanks={"hidden": MAX_SAFE - 2})
        await self.save((self.alpha, {T: 0, OTHER: 1}))
        self.assertEqual(self.views[self.alpha]["manualRanks"], {T: MAX_SAFE - 1, OTHER: MAX_SAFE})
        await self.blocked((self.alpha, {T: 1}), (self.beta, {T: 0}))
        # No new slot is needed when swapping the two already assigned positions.
        await self.save((self.alpha, {T: 1, OTHER: 0}))
        self.assertEqual(self.views[self.alpha]["manualRanks"], {T: MAX_SAFE, OTHER: MAX_SAFE - 1})


def main():
    # Explicit selection excludes the inherited product suite. Avoid printing fixtures on failure.
    logging.getLogger("asyncio").setLevel(logging.ERROR)
    cases = []
    for feature, method in (
        ("F21-120", "before_read"),
        ("F21-120", "during_read"),
        ("F21-121", "cached_scope"),
        ("F21-123", "hidden_order"),
        ("F21-123", "hidden_ranks"),
        ("F21-126", "last_observation"),
        ("F21-126", "last_signed_out"),
        ("F21-130", "rank_overflow"),
        ("F21-131", "legacy_slot"),
    ):
        probe = OrderLimits("test_" + method)
        result = unittest.TestResult()
        probe.run(result)
        passed = result.wasSuccessful() and not result.skipped and result.testsRun == 1
        row = {"id": feature, "case": method, "passed": passed}
        if passed:
            if method == "legacy_slot":
                row.update(status=probe.status, newFirst=True, hiddenUnmoved=True)
            else:
                row.update(status=probe.status, unchanged=True, noWake=True)
        cases.append(row)
    print(json.dumps({"cases": cases}, separators=(",", ":")))
    return 0 if all(row["passed"] for row in cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
