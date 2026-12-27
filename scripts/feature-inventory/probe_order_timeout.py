"""Exercise F21-120 via in-process ASGI, unmodified deadlines and two synthetic targets."""

import asyncio
import json
import logging
import unittest
from unittest.mock import patch

from codex_rc.server.preferences import PreferenceSlots
from test_session_order import ORDER, SessionOrderTests, preferences
from test_sessions import T


class OrderTimeout(SessionOrderTests):
    async def asyncSetUp(self):
        # As in test_preference_slots, expose the actual limiter installed by the app.
        self.slots = PreferenceSlots()
        with patch("codex_rc.server.preferences.PreferenceSlots", return_value=self.slots):
            await super().asyncSetUp()

    def state(self):
        # Include durable rows, preference notification counters and general wake counters.
        return self.snapshot(), [self.runtime.active[t].manager.revision for t in self.ids]

    def assert_idle(self):
        self.assertFalse(self.slots.active)
        self.assertFalse(self.slots.waiting)

    async def test_total_deadline(self):
        a, b = self.ids
        await self.save((a, {T: 0}), (b, {T: 1}))
        before = self.state()
        phases = []
        cancelled = []
        self.assert_idle()

        def delayed(target, wire):
            send = wire.send

            async def simulated_send(raw):
                method = json.loads(raw).get("method")
                if method in ("thread/list", "account/read"):
                    self.assertEqual(dict(self.slots.active), {target: 1})
                    phases.append((target, method))
                    # Every delay is shorter than the per-call budget. Only the aggregate
                    # exceeds 20 seconds. RPC response timers start after send returns.
                    try:
                        await asyncio.sleep(12 if len(phases) == 4 else 4)
                    except asyncio.CancelledError:
                        cancelled.append((target, method))
                        raise
                await send(raw)

            return patch.object(wire, "send", simulated_send)

        body = self.request((a, {T: 1}), (b, {T: 0}))
        loop = asyncio.get_running_loop()
        with delayed(a, self.wires["alpha"]), delayed(b, self.wires["beta"]):
            start = loop.time()
            async with asyncio.timeout(28):
                result = await self.a.patch(ORDER, json=body)
            elapsed = loop.time() - start
        self.assertGreaterEqual(elapsed, 19.9)
        self.assertLess(elapsed, 23)
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()["detail"], "暂时无法读取此环境的 Codex 数据。")
        self.assertEqual(
            phases,
            [(a, "thread/list"), (b, "thread/list"), (a, "account/read"), (b, "account/read")],
        )
        self.assertEqual(cancelled, [(b, "account/read")])
        self.assert_idle()
        self.assertEqual(self.state(), before)
        for target in self.ids:
            self.assertEqual(await self.read(target), self.views[target])
        self.assert_idle()
        self.assertEqual(self.state(), before)
        self.outcome = {
            "status": result.status_code,
            "elapsedMs": round(elapsed * 1000),
            "singleTargetPhases": len(phases),
            "cancelledLastRecheck": True,
            "readbackUnchanged": True,
        }

    async def test_shared_slots(self):
        a, b = self.ids
        before = self.state()
        gate = self.wires["beta"].pause_catalog = asyncio.Event()
        forward = self.request((a, {T: 1}), (b, {T: 0}))
        reverse = self.request((b, {T: 0}), (a, {T: 1}))
        self.assert_idle()
        async with asyncio.timeout(6), asyncio.TaskGroup() as group:
            # Reserve one ordinary reader slot. The reverse order uses the second
            # slot while waiting for the simulated catalog, without occupying A.
            async with self.slots.acquire(self.identity.user_id, b, readonly=True):
                held = group.create_task(self.a.patch(ORDER, json=reverse))
                try:
                    while not any(m == "thread/list" for m, _ in self.wires["beta"].calls):
                        await asyncio.sleep(0.002)
                    self.assertEqual(dict(self.slots.active), {b: 2})
                    clock = asyncio.get_running_loop().time
                    start = clock()
                    pending = group.create_task(self.a.patch(ORDER, json=forward))
                    while not self.slots.waiting:
                        await asyncio.sleep(0.002)
                    self.assertTrue(any(m == "thread/list" for m, _ in self.wires["alpha"].calls))
                    self.assertEqual(list(self.slots.waiting.values()), [(self.identity.user_id, b)])
                    self.assertEqual(dict(self.slots.active), {b: 2})
                    read = group.create_task(self.a.get(preferences(b)))
                    self.assertEqual(await self.read(a), self.views[a])
                    rejected = await pending
                    waited = clock() - start
                    self.assertGreaterEqual(waited, 0.74)
                    self.assertEqual(rejected.status_code, 429)
                    self.assertNotIn("retry-after", rejected.headers)
                    other = await read
                    self.assertEqual(other.status_code, 429)
                    self.assertEqual(other.headers.get("retry-after"), "1")
                    self.assertFalse(self.slots.waiting)
                    self.assertEqual(dict(self.slots.active), {b: 2})
                    self.assertFalse(held.done())
                    self.assertEqual(self.state(), before)
                finally:
                    gate.set()
        # Only the independently held request is allowed to commit after release.
        self.assertEqual(held.result().status_code, 200)
        self.assert_idle()
        self.outcome = {
            "status": rejected.status_code,
            "waitMs": round(waited * 1000),
            "writeRetryAfter": False,
            "busyReadStatus": other.status_code,
            "readRetryAfter": 1,
            "freeReadStatus": 200,
            "reverseStatus": held.result().status_code,
        }


def main():
    logging.getLogger("asyncio").setLevel(logging.ERROR)
    # The expected busy read would otherwise also log a random request ID.
    logging.getLogger("codex_rc.server.budget").setLevel(logging.ERROR)
    cases = []
    for name in ("total_deadline", "shared_slots"):
        probe = OrderTimeout("test_" + name)
        result = unittest.TestResult()
        probe.run(result)
        passed = result.wasSuccessful() and not result.skipped and result.testsRun == 1
        row = {"id": "F21-120", "case": name, "passed": passed}
        if passed:
            row.update(probe.outcome, rejectedUnchanged=True, rejectedNoWake=True, slotsReleased=True)
        cases.append(row)
    print(json.dumps({"cases": cases}, separators=(",", ":")))
    return 0 if all(row["passed"] for row in cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
