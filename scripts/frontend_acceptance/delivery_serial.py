"""W17-062, isolated two-device ASGI checks of ordered message dispatch.

PYTHONPATH=backend:tests .venv/bin/python -B scripts/frontend_acceptance/delivery_serial.py
"""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from catalog_fixture import FakeWire
from codex_rc.server import operation_execution
from test_device_commands import DeviceCommands
from test_sessions import T


class OrderedDelivery(DeviceCommands):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.assertIsInstance(self.wire, FakeWire)
        self.lanes = self.app.state.operation_executor.message_lanes
        self.key = self.identity.workspace_id, self.identity.user_id, self.target, self.epoch, T

    async def occupied(self, count, *, expire=False):
        # All bodies come from the two authenticated ASGI clients' own controls
        # before either device has received a new input boundary.
        clients = [self.a, self.peer, self.a, self.peer, self.a][: count + 1]
        messages = [await self.ordered_message(client, f"input-{i}") for i, client in enumerate(clients)]
        self.assertNotEqual(messages[0]["inputVersion"], messages[1]["inputVersion"])
        self.assertEqual(len({body["operationId"] for body in messages}), count + 1)
        entered, release = asyncio.Event(), asyncio.Event()
        send = self.entry.manager.send_message
        delays = []

        async def hold(*args, **kwargs):
            entered.set()
            await release.wait()
            return await send(*args, **kwargs)

        def timeout(delay):
            if delay != 10:  # Leave identity, journal read and command deadlines intact.
                return asyncio.timeout(delay)
            delays.append(delay)
            # Exercise cancellation on a genuinely occupied asyncio.Lock. Only
            # advance the second request's queue timeout, never event-loop time.
            return asyncio.timeout(0 if expire and len(delays) == 2 else delay)

        clock = SimpleNamespace(**vars(asyncio))
        clock.timeout = timeout
        tasks = []
        with (
            patch.object(operation_execution, "asyncio", clock),
            patch.object(self.entry.manager, "send_message", hold),
        ):
            async with asyncio.timeout(15):
                try:
                    for index in range(count):
                        pending = asyncio.create_task(clients[index].post(self.path, json=messages[index]))
                        tasks.append(pending)
                        await entered.wait()
                        while self.lanes[self.key].count != index + 1:
                            if pending.done():
                                self.fail(f"queued request {index} returned {pending.result().status_code}")
                            await asyncio.sleep(0)
                    self.assertEqual(list(self.lanes), [self.key])
                    self.assertTrue(self.lanes[self.key].lock.locked())
                    refused = await clients[-1].post(self.path, json=messages[-1])
                    self.before_dispatch(refused, "WRITE_BUSY", 429)
                    self.assertEqual((await clients[-1].get(self.record_path(messages[-1]))).status_code, 404)
                    self.assertEqual(self.lanes[self.key].count, count)
                    self.assertEqual(delays, [10] * (count + int(expire)))
                    self.assertFalse(any(task.done() for task in tasks))
                    self.assertFalse(self.calls("turn/start") or self.calls("turn/steer"))
                finally:
                    release.set()
                    results = await asyncio.gather(*tasks)

        self.assertEqual(self.lanes, {})
        self.assertEqual([r.json()["state"] for r in results], ["confirmed"] * count)
        self.assertEqual(len(self.calls("turn/start")), 1)
        self.assertEqual(len(self.calls("turn/steer")), count - 1)
        self.assertEqual(
            [p["expectedTurnId"] for p in self.calls("turn/steer")], [self.wire.active_turn] * (count - 1)
        )
        self.assertEqual(
            [p["clientUserMessageId"] for p in self.calls("turn/start") + self.calls("turn/steer")],
            [body["operationId"] for body in messages[:count]],
        )

    async def test_W17_062_capacity(self):
        await self.occupied(4)

    async def test_W17_062_timeout(self):
        await self.occupied(1, expire=True)


if __name__ == "__main__":
    # Exercise the existing integration fixtures separately so a failed
    # predecessor or stale device never shares database state with the next test.
    names = (
        "test_W17_062_capacity",
        "test_W17_062_timeout",
        "test_ordered_messages_follow_the_predecessor_and_preserve_original_receipt",
        "test_ordered_message_starts_after_predecessor_finishes",
        "test_ordered_messages_require_device_version_and_reject_an_external_turn",
        "test_ordered_message_never_dispatches_after_an_unknown_predecessor",
        "test_queued_plan_message_cannot_steer_in_default_mode",
        "test_queued_plan_message_cannot_start_a_default_turn",
    )
    suite = unittest.TestSuite(OrderedDelivery(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful() or result.testsRun != len(names))
