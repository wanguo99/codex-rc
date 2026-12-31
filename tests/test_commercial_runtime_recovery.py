"""Saved SSH recovery is independent of catalog polling and automatic scan retries."""

from unittest.mock import patch
from uuid import uuid4

from catalog_fixture import CatalogFixture
from codex_rc.recovery import quarantine
from codex_rc.server.device_recovery import stage_import_checks
from codex_rc.server.connection_policy import RECOVERY_STABLE_SECONDS
from codex_rc.server.runtime import RECOVERY_OFFSETS
from codex_rc.server.vault import initialize_vault_key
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

    async def import_connections(self):
        await self.runtime.stop(self.target)
        repo = self.runtime.registry.repo
        # Simulate the released checkpoint in the private fixture. Reconciliation
        # and revocation of old browser sessions run separately in backup tests.
        with repo.db(write=True) as db:
            stage_import_checks(db)
            quarantine(db, "fixture")
            db.execute("UPDATE restore_checkpoint SET state='released'")
        self.runtime.resume_recovery()
        self.runtime.restore_after_login(self.original.owner, repo.path.parent)

    async def test_import_without_proof_requires_one_explicit_verified_saved_reconnect(self):
        await self.import_connections()
        self.assertNotIn(self.target, self.runtime.active)
        self.assertNotIn(self.target, self.runtime.recovering)
        for _ in range(2):
            status = (await self.a.get(self.root + "/status")).json()
            self.assertEqual(status["state"], "offline")
            self.assertEqual(status["errorCode"], "import_verification_required")
            self.assertFalse(status["manuallyDisconnected"])
        self.assertEqual((await self.b.get(self.root + "/status")).status_code, 404)
        self.assertFalse(self.attempts)
        response = await self.a.post(self.root + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(response.status_code, 202, response.text)
        await until(lambda: self.runtime.active[self.target].online)
        self.assertEqual(len(self.attempts), 1)
        self.assertIn("account/read", [method for method, _ in self.attempts[0][0].calls])
        await self.runtime.stop(self.target)
        status = (await self.a.get(self.root + "/status")).json()
        self.assertIsNone(status["errorCode"])
        self.assertEqual(status["recoveryPolicy"], "legacy")
        self.runtime.restore_after_login(self.original.owner, self.runtime.registry.repo.path.parent)
        await until(lambda: self.runtime.active[self.target].online)
        self.assertEqual(len(self.attempts), 2)

    async def test_import_one_off_password_does_not_validate_a_different_saved_credential(self):
        await self.import_connections()
        body = {"operationId": str(uuid4()), "method": "password", "password": "once"}
        self.assertEqual((await self.a.post(self.root + "/connect", json=body)).status_code, 202)
        await until(lambda: self.runtime.active[self.target].online)
        await self.runtime.stop(self.target)
        self.runtime.restore_after_login(self.original.owner, self.runtime.registry.repo.path.parent)
        self.assertNotIn(self.target, self.runtime.active)
        status = (await self.a.get(self.root + "/status")).json()
        self.assertEqual(status["errorCode"], "import_verification_required")
        self.assertEqual(len(self.attempts), 1)

    async def test_import_complete_proof_preserves_extended_policy_and_rechecks_account(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.03,)):
            await self.import_connections()
            await until(lambda: self.attempts and self.runtime.active[self.target].online)
        self.assertEqual(len(self.attempts), 1)
        status = (await self.a.get(self.root + "/status")).json()
        self.assertIsNone(status["errorCode"])
        self.assertEqual(status["recoveryPolicy"], "enabled")
        self.assertIn("account/read", [method for method, _ in self.attempts[0][0].calls])

    async def test_import_proof_for_an_old_attempt_needs_owner_verification(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        with self.runtime.registry.repo.db(write=True) as db:
            db.execute(
                "UPDATE target_recovery SET operation_id=? WHERE target_id=?",
                (str(uuid4()), self.target),
            )
        await self.import_connections()
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertNotIn(self.target, self.runtime.active)
        status = (await self.a.get(self.root + "/status")).json()
        self.assertEqual(status["errorCode"], "import_verification_required")
        self.assertFalse(self.attempts)

    async def test_import_incomplete_proof_never_starts_until_verified(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        with self.runtime.registry.repo.db(write=True) as db:
            db.execute("UPDATE target_recovery SET operation_id=NULL WHERE target_id=?", (self.target,))
        await self.import_connections()
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertNotIn(self.target, self.runtime.active)
        status = (await self.a.get(self.root + "/status")).json()
        self.assertEqual(status["errorCode"], "import_verification_required")
        response = await self.a.post(self.root + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(response.status_code, 202, response.text)
        await until(lambda: self.runtime.active[self.target].online)
        await self.runtime.stop(self.target)
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.03,)):
            self.runtime.resume_recovery()
            await until(lambda: len(self.attempts) == 2 and self.runtime.active[self.target].online)

    async def test_import_reverification_cannot_transfer_extended_authority_to_another_account(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        with self.runtime.registry.repo.db(write=True) as db:
            db.execute("UPDATE target_recovery SET operation_id=NULL WHERE target_id=?", (self.target,))
        await self.import_connections()
        factory = self.runtime.transport_factory

        def changed(*args, **kwargs):
            wire = factory(*args, **kwargs)
            wire.account_id = "different"
            return wire

        self.runtime.transport_factory = changed
        response = await self.a.post(self.root + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(response.status_code, 202, response.text)
        await until(lambda: self.runtime.active[self.target].online)
        await self.runtime.stop(self.target)
        self.runtime.resume_recovery()
        self.runtime.restore_after_login(self.original.owner, self.runtime.registry.repo.path.parent)
        self.assertNotIn(self.target, self.runtime.active)
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertEqual(len(self.attempts), 1)

    async def test_import_disabled_policy_remains_offline(self):
        self.assertEqual((await self.set_policy("disabled")).status_code, 200)
        await self.import_connections()
        status = (await self.a.get(self.root + "/status")).json()
        self.assertEqual(status["recoveryPolicy"], "disabled")
        self.assertIsNone(status["errorCode"])
        self.assertNotIn(self.target, self.runtime.active)
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertFalse(self.attempts)

    async def test_import_manual_disconnect_remains_offline(self):
        self.assertEqual((await self.a.post(self.root + "/disconnect", json={})).status_code, 200)
        await self.import_connections()
        status = (await self.a.get(self.root + "/status")).json()
        self.assertTrue(status["manuallyDisconnected"])
        self.assertIsNone(status["errorCode"])
        self.assertNotIn(self.target, self.runtime.active)
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertFalse(self.attempts)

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
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)):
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
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)):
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
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02,)):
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

    async def set_policy(self, policy, revision=0, client=None):
        return await (client or self.a).post(
            self.root + "/recovery",
            json={
                "policy": policy,
                "expectedRevision": revision,
                "connectionEpoch": self.original.manager.epoch,
            },
        )

    async def test_disabled_policy_persists_and_rejects_stale_or_foreign_changes(self):
        self.assertEqual((await self.set_policy("disabled", client=self.b)).status_code, 404)
        reply = await self.set_policy("disabled")
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["recoveryPolicy"], "disabled")
        self.assertEqual((await self.set_policy("legacy")).status_code, 409)
        await self.wires["alpha"].q.put(None)
        await until(lambda: self.target not in self.runtime.active)
        self.runtime.restore_after_login(self.original.owner, self.runtime.registry.repo.path.parent)
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertNotIn(self.target, self.runtime.active)
        self.assertEqual(
            (await self.a.post(self.root + "/reconnect", json={"operationId": str(uuid4())})).status_code, 202
        )
        await until(lambda: self.runtime.active[self.target].online)
        self.assertEqual((await self.a.get(self.root + "/status")).json()["recoveryPolicy"], "disabled")

    async def test_extended_recovery_restart_single_chain_and_disconnect(self):
        reply = await self.set_policy("enabled")
        self.assertEqual(reply.status_code, 200, reply.text)
        await self.runtime.stop(self.target)
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.03, 0.1, 0.2, 0.3, 0.4)):
            self.runtime.resume_recovery()
            self.runtime.resume_recovery()
            await until(
                lambda: self.target in self.runtime.active and self.runtime.active[self.target].online
            )
            self.assertEqual(len(self.attempts), 1)
            wire, _ = self.attempts[0]
            self.assertEqual(
                [method for method, _ in wire.calls], ["initialize", "thread/list", "account/read"]
            )
            self.assertFalse(wire.responses)
            await self.wires["alpha"].q.put(None)
            await until(lambda: self.target in self.runtime.recovering)
            await self.a.post(self.root + "/disconnect", json={})
            self.runtime.resume_recovery()
            self.assertNotIn(self.target, self.runtime.recovering)
            self.assertNotIn(self.target, self.runtime.active)

    async def test_extended_start_claim_is_durable_and_not_repeated_after_fast_loss(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        factory = self.runtime.transport_factory
        checks = []

        def probe(binding, credential, *, authorize_start):
            wire = factory(binding, credential, authorize_start=authorize_start)
            connect = wire.connect

            async def missing():
                if authorize_start:
                    authorize_start()
                    checks.append("start")
                    authorize_start()
                return await connect()

            wire.connect = missing
            return wire

        self.runtime.transport_factory = probe
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)):
            await self.drop_and_wait()
            await self.drop_and_wait()
            self.assertEqual(checks, ["start"])
            self.assertIsNone(self.attempts[-1][1])

    async def test_extended_account_change_stops_before_publish(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        factory = self.runtime.transport_factory

        def changed(*args, **kwargs):
            wire = factory(*args, **kwargs)
            wire.account_id = "other-workspace"
            return wire

        self.runtime.transport_factory = changed
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)):
            await self.wires["alpha"].q.put(None)
            await until(lambda: self.attempts and self.target not in self.runtime.active)
        self.runtime.resume_recovery()
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertEqual(
            (await self.a.get(self.root + "/status")).json()["errorCode"], "codex_account_changed"
        )

    def test_extended_budget_later_of_backoff_and_rate_limit(self):
        from codex_rc.server.device_recovery import deadline

        offsets = (3, 5, 15, 30, 60)
        self.assertEqual(deadline(60, 5, offsets, [3, 5, 15, 30, 60], lambda *_: 1), 303)
        self.assertEqual(deadline(305, 6, offsets, [], lambda *_: 2), 607)
        self.assertEqual(deadline(608, 50, offsets, [], lambda *_: 3), 911)

    async def test_disable_while_waiting_and_explicit_reconnect_replace_timer(self):
        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        await self.wires["alpha"].q.put(None)
        await until(lambda: self.target in self.runtime.recovering)
        waiting = self.runtime.recovering[self.target]
        self.assertEqual((await self.set_policy("disabled", 1)).status_code, 409)
        response = await self.a.post(self.root + "/reconnect", json={"operationId": str(uuid4())})
        self.assertEqual(response.status_code, 202)
        await until(lambda: self.target in self.runtime.active and self.runtime.active[self.target].online)
        self.assertTrue(waiting.task.cancelled())
        await self.wires["alpha"].q.put(None)
        await until(lambda: self.target in self.runtime.recovering)
        epoch = self.runtime.recovering[self.target].epoch
        reply = await self.a.post(
            self.root + "/recovery",
            json={"policy": "disabled", "connectionEpoch": epoch, "expectedRevision": 1},
        )
        self.assertEqual(reply.status_code, 200)
        self.runtime.resume_recovery()
        self.assertNotIn(self.target, self.runtime.recovering)
        self.assertEqual(len(self.attempts), 1)

    async def test_extended_no_web_session_pauses_and_never_replays_after_unknown_start(self):
        import asyncio

        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        factory = self.runtime.transport_factory
        dispatched = asyncio.Event()

        def delayed(binding, credential, *, authorize_start):
            wire = factory(binding, credential, authorize_start=authorize_start)

            async def lost_reply():
                authorize_start()
                dispatched.set()
                await asyncio.Future()

            wire.connect = lost_reply
            return wire

        self.runtime.transport_factory = delayed
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02, 0.05, 0.10, 0.15, 0.20)):
            await self.wires["alpha"].q.put(None)
            await asyncio.wait_for(dispatched.wait(), 3)
            await self.runtime.stop(self.target)
            self.runtime.transport_factory = factory
            self.runtime.resume_recovery()
            await until(
                lambda: self.target in self.runtime.active and self.runtime.active[self.target].online
            )
            self.assertIsNone(self.attempts[-1][1])
            await self.runtime.stop(self.target)
            with self.runtime.registry.repo.db(write=True) as db:
                db.execute("DELETE FROM web_sessions WHERE user_id=?", (self.identity.user_id,))
            self.runtime.resume_recovery()
            self.assertNotIn(self.target, self.runtime.recovering)

    async def test_disabled_during_handshake_cancels_only_automatic_transport(self):
        import asyncio

        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        factory = self.runtime.transport_factory
        arrived = asyncio.Event()

        def delayed(binding, credential, *, authorize_start):
            wire = factory(binding, credential, authorize_start=authorize_start)

            async def handshake():
                arrived.set()
                await asyncio.Future()

            wire.connect = handshake
            return wire

        self.runtime.transport_factory = delayed
        with patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.01, 0.05, 0.10, 0.15, 0.20)):
            await self.wires["alpha"].q.put(None)
            await asyncio.wait_for(arrived.wait(), 3)
            epoch = self.runtime.active[self.target].manager.epoch
            response = await self.a.post(
                self.root + "/recovery",
                json={"policy": "disabled", "expectedRevision": 1, "connectionEpoch": epoch},
            )
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(self.target, self.runtime.active)
            self.assertNotIn(self.target, self.runtime.recovering)
            with self.assertRaises(PermissionError):
                self.attempts[-1][1]()
            self.assertTrue(self.runtime.active[self.ids[1]].online)

    async def test_extended_rechecks_binding_after_native_identity_read(self):
        from dataclasses import replace
        from codex_rc.server import device_recovery

        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        original = device_recovery.digest
        resolve = self.runtime.registry.resolve
        changed = False

        async def change_binding(*args):
            nonlocal changed
            value = await original(*args)
            changed = True
            return value

        def current(*args, **kwargs):
            value = resolve(*args, **kwargs)
            return replace(value, port=2222) if changed else value

        with (
            patch("codex_rc.server.runtime.RECOVERY_OFFSETS", (0.02, 0.07, 0.12, 0.17, 0.22)),
            patch.object(device_recovery, "digest", change_binding),
            patch.object(self.runtime.registry, "resolve", current),
        ):
            await self.wires["alpha"].q.put(None)
            await until(
                lambda: (
                    changed
                    and (self.target not in self.runtime.active or self.runtime.active[self.target].online)
                )
            )
            self.assertNotIn(self.target, self.runtime.active)
            self.assertNotIn(self.target, self.runtime.recovering)
            self.runtime.resume_recovery()
            self.assertNotIn(self.target, self.runtime.recovering)

    async def test_extended_outage_then_fast_loss_and_stable_reset(self):
        import asyncio
        import time
        from types import SimpleNamespace

        from codex_rc.server.connection_attempts import VERIFIED_TRANSPORT_LOST

        self.assertEqual((await self.set_policy("enabled")).status_code, 200)
        factory = self.runtime.transport_factory
        elapsed = 0
        started = time.time() + 1
        ticks = []

        async def advance(delay):
            nonlocal elapsed
            elapsed += delay
            ticks.append(elapsed)
            await asyncio.sleep(0)

        def offline(binding, credential, *, authorize_start):
            wire = factory(binding, credential, authorize_start=authorize_start)

            async def fail():
                raise TransportFailure(VERIFIED_TRANSPORT_LOST, retryable=True)

            if len(self.attempts) <= 6:
                wire.connect = fail
            return wire

        self.runtime.transport_factory = offline
        clock = SimpleNamespace(**vars(asyncio))
        clock.sleep = advance
        with (
            patch("codex_rc.server.runtime.asyncio", clock),
            patch("codex_rc.server.runtime.time", lambda: started + elapsed),
            patch("codex_rc.server.runtime.monotonic", lambda: 100 + elapsed),
        ):
            await self.drop_and_wait()
            self.assertEqual(ticks[:6], [3, 5, 15, 30, 60, 303])
            self.assertTrue(300 <= ticks[6] - ticks[5] <= 310)
            await self.drop_and_wait()
            self.assertTrue(300 <= ticks[7] - ticks[6] <= 310)
            elapsed += RECOVERY_STABLE_SECONDS + 1
            await self.drop_and_wait()
            self.assertAlmostEqual(ticks[8] - ticks[7], RECOVERY_STABLE_SECONDS + 4)
