"""Codex RC journal integration regressions using an isolated synthetic App Server fixture."""

import asyncio
import json
from time import time
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient

from browser_client import COOKIE
from test_sessions import T


from central_catalog_fixture import CatalogFixture


class CatalogJournalTests(CatalogFixture):
    async def test_unknown_operation_blocks_replay_until_review(self):
        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        operation = lambda **fields: {"connectionEpoch": epoch, "operationId": str(uuid4()), **fields}
        self.assertEqual((await self.a.post(base + "/resume", json=operation())).json()["state"], "confirmed")
        self.wires["alpha"].fail_write = True
        body = operation(text="fixture unknown", expectedTurnId=None)
        result = await self.a.post(base + "/messages", json=body)
        self.assertEqual(result.json()["state"], "unknown", result.text)
        self.assertEqual((await self.a.post(base + "/messages", json=body)).json(), result.json())
        self.assertEqual(
            (
                await self.a.post(base + "/messages", json=operation(text="fixture", expectedTurnId=None))
            ).status_code,
            409,
        )
        path = f"/api/v2/targets/{target}/operations/{body['operationId']}"
        self.assertEqual((await self.b.get(path)).status_code, 404)
        self.assertEqual((await self.b.post(path + "/review")).status_code, 404)
        review = (await self.a.post(path + "/review")).json()
        self.assertTrue(review["reviewed"])
        self.assertEqual(review["state"], "unknown")
        self.assertEqual(sum(m == "turn/start" for m, _ in self.wires["alpha"].calls), 1)
        self.assertEqual((await self.a.get(path)).json(), review)

    async def test_account_scoped_journal_changes_device_reconnects_and_switches_accounts(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        epoch = self.runtime.active[target].manager.epoch
        first, second = str(uuid4()), str(uuid4())
        for op in (first, second):
            response = await self.a.post(
                base + f"/threads/{T}/resume", json={"connectionEpoch": epoch, "operationId": op}
            )
            self.assertEqual(response.json()["state"], "confirmed")
        history = base + "/operation-history"
        cursor = (await self.a.get(history, params={"limit": 1})).json()["nextCursor"]
        repo = self.runtime.registry.repo
        with repo.db() as db:
            row = db.execute("SELECT * FROM central_operations WHERE operation_id=?", (first,)).fetchone()
            self.assertEqual((row["actor_device"], row["origin_epoch"]), (self.identity.device_id, epoch))
            self.assertRegex(row["account_scope"], r"^[0-9a-f]{64}$")
        token = "fixture-second-device"
        repo.issue(self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600)
        async with AsyncBrowserClient(
            base_url=self.origin, transport=httpx.ASGITransport(app=self.app), cookies={COOKIE: token}
        ) as device:
            self.assertEqual((await device.get(base + "/operations/" + first)).json()["threadId"], T)
        await self.a.post(base + "/disconnect")
        self.assertEqual((await self.a.get(history)).json()["items"], [])
        self.assertEqual((await self.a.get(base + "/operations/" + first)).status_code, 404)
        response = await self.a.post(
            base + "/connect", json={"method": "password", "password": "fixture", "operationId": str(uuid4())}
        )
        self.assertEqual(response.status_code, 202)
        async with asyncio.timeout(4):
            while not self.runtime.active[target].online:
                await asyncio.sleep(0.01)
        self.assertEqual(len((await self.a.get(history)).json()["items"]), 2)
        self.assertEqual((await self.a.get(history, params={"cursor": cursor})).status_code, 409)
        cursor = (await self.a.get(history, params={"limit": 1})).json()["nextCursor"]
        self.wires["alpha"].account_id = "another-fixture-account"
        self.runtime.active[target].usage.cache.clear()
        self.assertEqual((await self.a.get(history, params={"cursor": cursor})).status_code, 409)
        self.assertEqual((await self.a.get(history)).json()["items"], [])
        self.assertEqual((await self.a.get(base + "/operations", params={"threadId": T})).json()["items"], [])
        self.assertEqual((await self.a.get(base + "/operations/" + first)).status_code, 404)

    async def test_unknown_native_identity_and_legacy_explicit_review(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        entry = self.runtime.active[target]
        epoch = entry.manager.epoch
        self.wires["alpha"].account_id = None
        entry.usage.cache.clear()
        resume = base + f"/threads/{T}/resume"
        op = str(uuid4())
        body = {"connectionEpoch": epoch, "operationId": op}
        rejected = await self.a.post(resume, json=body)
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(rejected.json()["code"], "NATIVE_IDENTITY_UNAVAILABLE")
        record = base + "/operations/" + op
        self.assertEqual((await self.a.get(record)).status_code, 404)
        repo = self.runtime.registry.repo
        # Historical unknowns predate native identity tracking. A modern write must never create one.
        with repo.db(write=True) as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM central_operations WHERE operation_id=?", (op,)).fetchone()
            )
            db.execute(
                """INSERT INTO central_operations
                 (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                  created_at,updated_at,account_scope,actor_device,origin_epoch)
                 VALUES (?,?,?,?,?,'resume','fixture-digest','unknown',1,2,NULL,NULL,NULL)""",
                (target, self.identity.workspace_id, self.identity.user_id, op, T),
            )
        self.assertIsNone((await self.a.get(record)).json()["threadId"])
        self.wires["alpha"].account_id = "new-fixture-account"
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(base + "/operation-history")).json()["items"], [])
        self.assertEqual(
            (await self.a.post(resume, json={**body, "operationId": str(uuid4())})).status_code, 409
        )
        self.assertFalse(any(m == "thread/resume" for m, _ in self.wires["alpha"].calls))
        await self.a.post(base + "/disconnect")
        self.assertIsNone((await self.a.get(record)).json()["threadId"])
        self.assertEqual((await self.b.post(record + "/review")).status_code, 404)
        reviewed = (await self.a.post(record + "/review")).json()
        self.assertEqual(
            (reviewed["state"], reviewed["reviewed"], reviewed["threadId"]), ("unknown", True, None)
        )

    async def test_audit_failure_after_upstream_delivery_blocks_replay_and_recovers_unknown(self):
        target = self.ids[0]
        base = "/api/v2/targets/" + target
        repo = self.runtime.registry.repo
        body = {"operationId": str(uuid4()), "connectionEpoch": self.runtime.active[target].manager.epoch}
        with repo.db(write=True) as db:
            db.execute("""CREATE TRIGGER fixture_audit_fail BEFORE INSERT ON audit WHEN NEW.outcome='confirmed'
                          BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        url = base + f"/threads/{T}/resume"
        self.assertEqual((await self.a.post(url, json=body)).status_code, 503)
        with repo.db(write=True) as db:
            db.execute("DROP TRIGGER fixture_audit_fail")
        receipt = await self.a.get(base + "/operations/" + body["operationId"])
        self.assertEqual(receipt.json()["state"], "unknown", receipt.text)
        self.assertEqual((await self.a.post(url, json=body)).json()["state"], "unknown")
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wires["alpha"].calls), 1)
        review = base + "/operations/" + body["operationId"] + "/review"
        for _ in range(2):
            self.assertTrue((await self.a.post(review)).json()["reviewed"])
        with repo.db() as db:
            rows = db.execute(
                "SELECT action,outcome,user_id,device_id FROM audit WHERE operation_id=? ORDER BY id",
                (body["operationId"],),
            ).fetchall()
        self.assertEqual(
            [(r["action"], r["outcome"]) for r in rows],
            [("thread.resume", "submitting"), ("thread.resume", "unknown"), ("operation.review", "success")],
        )
        self.assertTrue(
            all(
                (r["user_id"], r["device_id"]) == (self.identity.user_id, self.identity.device_id)
                for r in rows
            )
        )

    async def test_fast_native_confirmation_wins_over_http_and_disconnect(self):
        from codex_rc.central.operation_journal import CentralOperations

        repo = self.runtime.registry.repo
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        epoch = self.runtime.active[target].manager.epoch
        await self.a.post(base + "/resume", json={"operationId": str(uuid4()), "connectionEpoch": epoch})
        mgr = self.runtime.active[target].manager
        mgr.event(
            {
                "id": 7,
                "method": "item/commandExecution/requestApproval",
                "params": {"threadId": T, "availableDecisions": ["decline"], "command": "fixture"},
            },
            mgr.last_seq + 1,
        )
        key = next(iter(mgr.states[T].pending))
        wire = self.wires["alpha"]
        send = wire.send

        async def immediate(raw):
            await send(raw)
            packet = json.loads(raw)
            if "result" in packet and "method" not in packet:
                mgr.event(
                    {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 7}},
                    mgr.last_seq + 1,
                )

        wire.send = immediate
        op = str(uuid4())
        pending = (await self.a.get(base + "/interactions")).json()["pending"]
        self.assertEqual(pending[0]["key"], key)
        result = await self.a.post(
            base + f"/interactions/{key}/responses",
            json={
                "contextVersion": pending[0]["contextVersion"],
                "operationId": op,
                "connectionEpoch": epoch,
                "choice": "decline",
            },
        )
        self.assertEqual(result.json()["state"], "confirmed")
        journal = CentralOperations(self.runtime.registry, b"d" * 32)
        journal.confirmed_interaction(target, op)
        journal.connection_lost(target)
        with repo.db() as db:
            self.assertEqual(
                [
                    r[0]
                    for r in db.execute("SELECT outcome FROM audit WHERE operation_id=? ORDER BY id", (op,))
                ],
                ["submitting", "confirmed"],
            )

    async def test_unfinished_journal_becomes_unknown_on_restart(self):
        from codex_rc.central.operation_journal import CentralOperations

        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        body = {"connectionEpoch": epoch, "operationId": str(uuid4())}
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        with self.runtime.registry.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_operations SET state='submitting' WHERE operation_id=?",
                (body["operationId"],),
            )
        CentralOperations(self.runtime.registry, b"d" * 32)
        result = (await self.a.post(base + "/resume", json=body)).json()
        self.assertEqual(result["state"], "unknown")
        self.assertEqual(sum(m == "thread/resume" for m, _ in self.wires["alpha"].calls), 1)
