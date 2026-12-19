"""Saved SSH recovery is independent of catalog polling and automatic scan retries."""

from unittest.mock import patch
from uuid import uuid4

from central_catalog_fixture import CatalogFixture
from codex_rc.central.runtime import RECOVERY_OFFSETS, RECOVERY_STABLE_SECONDS
from codex_rc.central.vault import initialize_vault_key
from codex_rc.transport import TransportFailure
from test_commercial_runtime_events import until


class RecoveryTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.target = self.ids[0]
        self.root = f"/api/v2/targets/{self.target}"
        registry = self.runtime.registry
        initialize_vault_key(registry, registry.repo.path.parent)
        await self.runtime.stop(self.target)
        credential = {
            "method": "password",
            "password": "fixture",
            "remember": True,
            "operationId": str(uuid4()),
        }
        self.assertEqual((await self.a.post(self.root + "/connect", json=credential)).status_code, 202)
        await until(lambda: self.runtime.active[self.target].online)
        self.original = self.runtime.active[self.target]
        self.attempts = []
        factory = self.runtime.transport_factory

        def recover(binding, credential, *, authorize_start):
            wire = factory(binding, credential, authorize_start=authorize_start)
            self.attempts.append((wire, authorize_start))
            return wire

        self.runtime.transport_factory = recover

    async def drop_and_wait(self):
        previous = self.runtime.active[self.target]
        await self.wires["alpha"].q.put(None)
        await until(
            lambda: (
                self.target in self.runtime.active
                and self.runtime.active[self.target] is not previous
                and self.runtime.active[self.target].online
            )
        )
        current = self.runtime.active[self.target]
        self.assertNotEqual(previous.manager.epoch, current.manager.epoch)
        self.assertFalse(previous.manager.states or previous.manager.verified)
        self.assertIsNone(previous.scan_task)
        return current

    async def test_five_recoveries_and_four_regular_connections_have_independent_limits(self):
        self.assertEqual(RECOVERY_OFFSETS, (3, 5, 15, 30, 60))
        self.assertEqual(RECOVERY_STABLE_SECONDS, 30)
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)):
            for n in range(1, 6):
                current = await self.drop_and_wait()
                self.assertEqual(len(current.recovery.deadlines), 5 - n)
            await self.wires["alpha"].q.put(None)
            await until(lambda: self.target not in self.runtime.active)
            self.assertNotIn(self.target, self.runtime.recovering)
        for _ in range(2):
            status = (await self.a.get(self.root + "/status")).json()
            self.assertEqual(status["errorCode"], "codex_recovery_exhausted")
            await self.a.get("/api/v2/diagnostics")
            await self.a.get(self.root + "/pending")
        self.assertEqual(len(self.attempts), 5)
        for wire, authorize_start in self.attempts:
            self.assertIsNone(authorize_start)
            self.assertEqual([method for method, _ in wire.calls], ["initialize", "thread/list"])
            self.assertFalse(wire.responses)
        # CatalogFixture opened once, then setup explicitly connected once to
        # verify an encrypted credential. Two normal attempts remain.
        for status in (202, 202, 429):
            result = await self.a.post(self.root + "/reconnect", json={"operationId": str(uuid4())})
            self.assertEqual(result.status_code, status)
            if status == 202:
                await until(lambda: self.runtime.active[self.target].online)
                await self.runtime.stop(self.target)
        self.assertEqual(len(self.attempts), 7)
        self.assertTrue(self.runtime.active[self.ids[1]].online)

    async def test_stable_recovery_starts_new_round_and_host_failure_stops_it(self):
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)):
            first = await self.drop_and_wait()
            self.assertEqual(len(first.recovery.deadlines), 4)
            first.verified_since -= RECOVERY_STABLE_SECONDS
            second = await self.drop_and_wait()
            self.assertEqual(len(second.recovery.deadlines), 4)
            factory = self.runtime.transport_factory

            async def refuse():
                raise TransportFailure("ssh_host_identity", retryable=False)

            def changed_host(*args, **kwargs):
                wire = factory(*args, **kwargs)
                wire.connect = refuse
                return wire

            self.runtime.transport_factory = changed_host
            await self.wires["alpha"].q.put(None)
            await until(lambda: len(self.attempts) == 3 and self.target not in self.runtime.active)
            self.assertNotIn(self.target, self.runtime.recovering)
            self.assertFalse(self.attempts[-1][0].calls)
            self.assertEqual(
                (await self.a.get(self.root + "/status")).json()["errorCode"], "ssh_host_identity"
            )

    async def test_retired_manager_cannot_invalidate_replacement(self):
        from unittest.mock import Mock

        self.runtime.on_connection_lost = Mock()
        self.runtime.on_thread_deleted = Mock()
        with patch("codex_rc.central.runtime.RECOVERY_OFFSETS", (0.02,)):
            current = await self.drop_and_wait()
        self.runtime.on_connection_lost.reset_mock()
        self.original.manager.on_disconnect()
        self.original.manager.on_thread_deleted("fixture")
        self.runtime.on_connection_lost.assert_not_called()
        self.runtime.on_thread_deleted.assert_not_called()
        current.manager.on_thread_deleted("fixture")
        self.runtime.on_thread_deleted.assert_called_once_with(self.target, "fixture")

    async def test_close_during_delay_drains_recovery_and_scan(self):
        await self.wires["alpha"].q.put(None)
        await until(lambda: self.target in self.runtime.recovering)
        pending = self.runtime.recovering[self.target].task
        other = self.runtime.active[self.ids[1]]
        await self.runtime.close()
        self.assertTrue(pending.done())
        self.assertTrue(other.task.done())
        self.assertIsNone(other.scan_task)
        self.assertFalse(self.runtime.recovering or self.runtime.active or self.attempts)
