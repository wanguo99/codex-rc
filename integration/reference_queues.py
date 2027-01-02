"""Finite queue contracts on the original Python modules with no receiver, provider or database."""

import asyncio
from collections import Counter, namedtuple
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from codex_rc.server import plan_history
from codex_rc.server.notifications import Notifications

Scope = namedtuple("Scope", "binding account")


class PlanLimits(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = Scope("device", "owner")
        self.entry = SimpleNamespace(thread_memory=SimpleNamespace(plans={}, deleted=set()))
        store = SimpleNamespace(path=None, key=os.urandom(32), observed_scope=lambda _: self.scope)
        self.history = plan_history.PlanHistory(store)

    def feed(self, key, revision):
        state = SimpleNamespace(
            id=str(key),
            task_plan=dict(steps=[{"step": "sample", "status": "inProgress"}]),
            plan_confirmed_at=revision,
        )
        self.history.observe(self.entry, state)

    async def test_cache_and_coalesced_bound(self):
        calls = []

        def replaced_save(path, cipher, scope, ident, record):
            calls.append((scope, ident, record[1]))

        with patch.object(plan_history, "_save", replaced_save):
            for i in range(128):
                self.feed(i, 0)
            self.assertEqual(len(self.history.pending), 128)
            memory = self.entry.thread_memory.plans
            self.assertEqual(list(memory), [("device", str(i)) for i in range(96, 128)])
            with self.assertLogs(plan_history.log, level="WARNING") as logs:
                self.feed(128, 1)
                self.feed(0, 1)
                self.feed(0, 2)
            self.assertEqual([r.getMessage() for r in logs.records], ["Plan history writer full"])
            self.assertEqual(len(memory), 32)
            self.assertIn(("device", "128"), memory)
            self.assertEqual(memory["device", "0"][1][1], 2)
            self.assertEqual(len(self.history.pending), 128)
            self.assertEqual(calls, [])
            await asyncio.wait_for(self.history.drain(), 10)
        self.assertEqual(calls, [(self.scope, str(i), 2 if i == 0 else 0) for i in range(128)])
        self.assertIsNone(self.history.worker)
        self.assertEqual(self.history.pending, {})

    async def test_scopes_are_distinct(self):
        one = self.scope
        two = Scope("other", "second")
        calls = []

        def save(path, cipher, scope, ident, record):
            calls.append((scope, ident, record[1]))

        with patch.object(plan_history, "_save", save):
            self.feed(0, 1)
            self.scope = two
            self.feed(0, 2)
            self.scope = one
            self.feed(0, 3)
            self.entry.thread_memory.deleted.add("removed")
            self.feed("removed", 4)
            await asyncio.wait_for(self.history.drain(), 5)
        self.assertEqual(calls, [(one, "0", 3), (two, "0", 2)])

    async def test_retry_and_continue(self):
        calls = []
        delays = []
        original = asyncio.sleep

        async def sleepy(value):
            delays.append(value)
            await original(value)

        def save(path, cipher, scope, ident, record):
            calls.append(ident)
            if ident == "1":
                raise OSError("fixture")

        with (
            patch.object(plan_history, "_save", save),
            patch.object(plan_history.asyncio, "sleep", sleepy),
            self.assertLogs(plan_history.log, level="WARNING") as logs,
        ):
            self.feed(1, 0)
            self.feed(2, 0)
            await asyncio.wait_for(self.history.drain(), 6)
        self.assertEqual(calls, ["1", "1", "1", "2"])
        self.assertEqual(delays, [0.2, 0.5])
        self.assertEqual(len(logs.records), 3)
        self.assertFalse(self.history.pending)

    async def test_newer_record_preempts_retry(self):
        calls = []
        original = asyncio.sleep
        delays = []

        async def update_during_wait(value):
            delays.append(value)
            self.feed(1, 2)
            await original(value)

        def save(path, cipher, scope, ident, record):
            calls.append(record[1])
            if record[1] == 1:
                raise OSError("fixture")

        with (
            patch.object(plan_history, "_save", save),
            patch.object(plan_history.asyncio, "sleep", update_during_wait),
            self.assertLogs(plan_history.log, level="WARNING"),
        ):
            self.feed(1, 1)
            await asyncio.wait_for(self.history.drain(), 6)
        self.assertEqual(calls, [1, 2])
        self.assertEqual(delays, [0.2])
        self.assertIsNone(self.history.worker)


class NotificationQueue(unittest.IsolatedAsyncioTestCase):
    async def test_one_error_and_bounded_backlog(self):
        conns = SimpleNamespace(registry=SimpleNamespace(repo=None), observations=Counter())
        dispatcher = Notifications(conns, SimpleNamespace(session_key=os.urandom(32)))
        entry = SimpleNamespace(
            target="synthetic",
            manager=SimpleNamespace(epoch=42),
            owner=SimpleNamespace(user_id="user", workspace_id="work"),
        )
        seen = []
        hold, started = asyncio.Event(), asyncio.Event()

        async def deliver(at, key):
            seen.append(key[-1])
            if key[-1] == "first":
                started.set()
                await hold.wait()
                raise RuntimeError("fixture")

        dispatcher.deliver = deliver

        def feed(key):
            dispatcher.enqueue(entry, "thread", "approval", key)

        worker = asyncio.create_task(dispatcher.run())
        try:
            feed("first")
            await asyncio.wait_for(started.wait(), 3)
            feed("first")
            for i in range(129):
                feed(str(i))
            self.assertEqual(dispatcher.queue.qsize(), 128)
            self.assertEqual(seen, ["first"])
            hold.set()
            await asyncio.wait_for(dispatcher.queue.join(), 5)
            self.assertEqual(conns.observations["notificationErrors"], 1)
            self.assertFalse(worker.done())
            feed("after")
            await asyncio.wait_for(dispatcher.queue.join(), 3)
            self.assertEqual(seen, ["first", *map(str, range(128)), "after"])
            self.assertEqual(conns.observations["notificationErrors"], 1)
        finally:
            worker.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await worker


if __name__ == "__main__":
    unittest.main(verbosity=2)
