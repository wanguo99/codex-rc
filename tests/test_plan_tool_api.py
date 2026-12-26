"""Target-scoped update_plan settings over isolated, owner-bound App Server wires."""

import asyncio
import json
from time import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient, login_cookie
from catalog_fixture import CatalogFixture, FakeWire
from codex_rc.rpc import AppServer
from test_plan_tool import HOME, NEXT_VERSION, VERSION, config_read, config_write


class PlanToolApiTests(CatalogFixture):
    async def asyncSetUp(self):
        self.config = config_read()
        self.config["layers"][0]["config"]["model"] = "private-fixture"
        self.writes = []
        self.readers = []
        self.reader_home = HOME
        self.read_error = self.write_error = self.after_read = None
        original = FakeWire.send

        async def send(wire, raw):
            msg = json.loads(raw)
            method = msg.get("method")
            if method == "initialize":
                result = {
                    "codexHome": self.reader_home if wire in self.readers else HOME,
                    "userAgent": "codex-rc/0.180.0 (Fixture)",
                }
            elif method == "config/read":
                self.assertIn(wire, self.readers)
                self.assertEqual(msg["params"], {"includeLayers": True, "excludeOrigins": True})
                wire.calls.append((method, msg["params"]))
                if self.read_error:
                    return await wire.q.put(json.dumps({"id": msg["id"], "error": self.read_error}))
                result = self.config
                if self.after_read:
                    self.after_read()
            elif method == "config/value/write":
                self.assertIs(wire, self.wires["alpha"])
                self.writes.append(msg["params"])
                if self.write_error:
                    return await wire.q.put(json.dumps({"id": msg["id"], "error": self.write_error}))
                version = NEXT_VERSION if self.config["layers"][0]["version"] == VERSION else VERSION
                self.config = config_read(msg["params"]["value"], version)
                result = config_write(version)
            else:
                return await original(wire, raw)
            await wire.q.put(json.dumps({"id": msg["id"], "result": result}))

        def reader(primary):
            wire = FakeWire("readonly")
            wire.account_type = primary.account_type
            wire.account_id = primary.account_id
            self.readers.append(wire)
            return wire

        self.enterContext(patch.object(FakeWire, "send", send))
        self.enterContext(patch.object(FakeWire, "history_transport", reader, create=True))
        await super().asyncSetUp()
        for wire in self.wires.values():
            wire.calls.clear()
        self.target = self.ids[0]
        self.base = f"/api/v2/targets/{self.target}"
        self.path = self.base + "/plan-tool"
        self.entry = self.runtime.active[self.target]
        self.epoch = self.entry.manager.epoch
        self.query = {"epoch": self.epoch}

    async def asyncTearDown(self):
        for wire in [*self.wires.values(), *self.readers]:
            for method, _ in wire.calls:
                self.assertNotIn(method, {"thread/resume", "thread/start", "thread/settings/update"})
                self.assertFalse(method.startswith(("turn/", "thread/goal/")))

    def sanitized(self, response):
        for secret in ("private-fixture", HOME, "config.toml", "sha256:", "workspaceRouting"):
            self.assertNotIn(secret, response.text)

    async def read(self):
        response = await self.a.get(self.path, params=self.query)
        self.sanitized(response)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def body(self, revision, enabled=True):
        return {
            "operationId": str(uuid4()),
            "connectionEpoch": self.epoch,
            "expectedRevision": revision,
            "enabled": enabled,
            "confirmed": True,
        }

    async def submit(self, body, expected="confirmed"):
        response = await self.a.patch(self.path, json=body)
        self.sanitized(response)
        self.assertEqual(response.status_code, 200, response.text)
        receipt = response.json()
        self.assertEqual(receipt["targetId"], self.target)
        self.assertIsNone(receipt["threadId"])
        self.assertEqual(receipt["action"], "plan_tool")
        self.assertEqual(receipt["state"], expected, response.text)
        self.assertEqual(receipt["operationId"], body["operationId"])
        return receipt

    async def reconnect(self, *, account_type="chatgpt", account_id="fixture-account"):
        await self.a.post(self.base + "/disconnect")
        response = await self.a.post(
            self.base + "/connect",
            json={"method": "password", "password": "fixture", "operationId": str(uuid4())},
        )
        self.assertEqual(response.status_code, 202, response.text)
        async with asyncio.timeout(3):
            while not self.runtime.active[self.target].online:
                await asyncio.sleep(0.01)
        self.entry = self.runtime.active[self.target]
        self.wires["alpha"].account_type = account_type
        self.wires["alpha"].account_id = account_id
        self.assertNotEqual(self.epoch, self.entry.manager.epoch)
        self.epoch = self.entry.manager.epoch
        self.query = {"epoch": self.epoch}

    async def test_explicit_switch_uses_fixed_native_key_and_opaque_revision_once(self):
        self.assertFalse(self.readers)
        first = await self.read()
        self.assertEqual(first["targetId"], self.target)
        self.assertEqual(first["epoch"], self.epoch)
        self.assertIsNone(first["enabled"])
        self.assertIsNone(first["pendingOperationId"])
        self.assertFalse(first["effective"])
        self.assertTrue(first["writable"])
        self.assertRegex(first["revision"], "^[0-9a-f]{64}$")
        self.assertNotIn(VERSION.split(":")[1], first["revision"])
        self.assertFalse(self.writes)
        body = self.body(first["revision"])
        receipt = await self.submit(body)
        self.assertEqual(await self.submit(body), receipt)
        lookup = await self.a.get(self.base + "/operations/" + body["operationId"])
        self.assertEqual(lookup.json(), receipt)
        duplicate = await self.a.patch(self.path, json={**body, "enabled": False})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["code"], "OPERATION_ID_CONFLICT")
        enabled = await self.read()
        self.assertTrue(enabled["enabled"])
        self.assertIsNone(enabled["pendingOperationId"])
        self.assertTrue(enabled["effective"])
        self.assertNotEqual(first["revision"], enabled["revision"])
        await self.submit(self.body(enabled["revision"]))
        await self.submit(self.body(first["revision"], False), "rejected")
        await self.submit(self.body(enabled["revision"], False))
        self.assertIs((await self.read())["enabled"], False)
        self.assertEqual(
            self.writes,
            [
                {
                    "keyPath": "tools.update_plan.enabled",
                    "mergeStrategy": "replace",
                    "expectedVersion": version,
                    "value": value,
                }
                for value, version in [(True, VERSION), (False, NEXT_VERSION)]
            ],
        )
        self.assertEqual(len(self.readers), 1)

    async def test_invalid_or_unconfirmed_requests_never_read_or_write_settings(self):
        body = self.body("a" * 64)
        for changes in (
            {"confirmed": 1},
            {"confirmed": False},
            {"confirmed": "true"},
            {"enabled": 1},
            {"enabled": "true"},
            {"pendingOperationId": str(uuid4())},
            {"expectedRevision": VERSION},
            {"expectedRevision": "G" * 64},
            {"filePath": HOME + "/config.toml"},
            {"keyPath": "other.feature"},
            {"value": "something"},
            {"profile": "custom"},
            {"cwd": "/synthetic"},
        ):
            response = await self.a.patch(self.path, json={**body, **changes})
            self.sanitized(response)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(response.json()["phase"], "before_dispatch")
        for field in body:
            invalid = body.copy()
            del invalid[field]
            self.assertEqual((await self.a.patch(self.path, json=invalid)).status_code, 422)
        bad = self.path + "?keyPath=other.feature"
        self.assertEqual((await self.a.patch(bad, json=body)).status_code, 422)
        self.assertEqual((await self.a.get(bad, params={**self.query, "cwd": "/x"})).status_code, 422)
        self.assertFalse(self.readers)
        self.assertFalse(self.writes)

    async def test_only_the_active_device_and_target_owner_can_read_or_change_config(self):
        body = self.body("a" * 64)
        self.assertEqual((await self.b.get(self.path, params=self.query)).status_code, 404)
        self.assertEqual((await self.b.patch(self.path, json=body)).status_code, 404)
        forged = {"X-RC-Device": "another-device"}
        self.assertEqual((await self.a.get(self.path, headers=forged, params=self.query)).status_code, 401)
        self.assertEqual((await self.a.patch(self.path, json=body, headers=forged)).status_code, 401)
        cross = await self.a.patch(self.path, json=body, headers={"origin": "https://other.invalid"})
        self.assertEqual(cross.status_code, 403)
        # This user is the platform administrator. An owner-only capability
        # must still disappear immediately when the target grant changes.
        with self.app.state.repository.db(write=True) as db:
            db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (self.target,))
        self.assertEqual((await self.a.get(self.path, params=self.query)).status_code, 404)
        self.assertEqual((await self.a.patch(self.path, json=body)).status_code, 404)
        self.assertFalse(self.readers)
        self.assertFalse(self.writes)

    async def test_revision_is_bound_to_browser_target_and_live_epoch(self):
        revision = (await self.read())["revision"]
        token = "fixture-second-browser"
        self.app.state.repository.issue(
            self.owner["id"], "hash", self.app.state.auth.digest(token), time() + 600
        )
        async with AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={login_cookie(self.app): token},
        ) as peer:
            snapshot = await peer.get(self.path, params=self.query)
            self.assertNotEqual(snapshot.json()["revision"], revision)
            wrong_device = await peer.patch(self.path, json=self.body(revision))
            self.assertEqual(wrong_device.json()["state"], "rejected")
        beta = self.ids[1]
        foreign = await self.a.patch(
            f"/api/v2/targets/{beta}/plan-tool",
            json={**self.body(revision), "connectionEpoch": self.runtime.active[beta].manager.epoch},
        )
        self.assertEqual(foreign.json()["state"], "rejected")
        self.assertEqual((await self.a.get(self.path, params={"epoch": "stale"})).status_code, 409)
        stale = await self.a.patch(self.path, json={**self.body(revision), "connectionEpoch": "stale"})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "STALE_SCOPE")
        self.assertFalse(self.writes)

    async def test_missing_isolated_reader_or_old_target_never_reads_configuration_on_primary(self):
        rpc = self.entry.rpc
        with patch.object(rpc, "server_version", (0, 179, 0)):
            self.assertEqual((await self.read())["reason"], "unsupported")
        # A bare AppServer has no isolated response channel.
        bare = AppServer(self.wires["alpha"], self.entry.manager.event)
        bare.codex_home, bare.server_version = HOME, (0, 180, 0)
        with patch.object(self.entry, "rpc", bare):
            state = await self.read()
            self.assertFalse(state["writable"])
            self.assertIsNone(state["revision"])
            self.assertEqual(state["reason"], "unsupported")
            await self.submit(self.body("1" * 64), "rejected")
        self.assertFalse(self.readers)
        self.assertFalse(self.writes)

    async def test_reader_home_or_native_account_mismatch_rejects_before_config_read(self):
        self.reader_home = "/another/.codex"
        response = await self.a.get(self.path, params=self.query)
        self.assertEqual(response.status_code, 503, response.text)
        self.assertNotIn(self.reader_home, response.text)
        self.assertFalse(any(m == "config/read" for m, _ in self.readers[0].calls))
        self.reader_home = HOME
        body = self.body((await self.read())["revision"])
        reader = self.readers[-1]
        reader.account_id = "different-workspace"
        reader.calls.clear()
        await self.submit(body, "rejected")
        self.assertFalse(any(m == "config/read" for m, _ in reader.calls))
        self.assertFalse(self.writes)
        self.assertFalse(self.entry.rpc.closed.is_set())

    async def test_owner_grant_removed_during_write_preflight_prevents_native_mutation(self):
        body = self.body((await self.read())["revision"])

        def revoke():
            with self.app.state.repository.db(write=True) as db:
                db.execute("UPDATE target_grants SET role='read' WHERE target_id=?", (self.target,))

        self.after_read = revoke
        response = await self.a.patch(self.path, json=body)
        self.assertEqual(response.status_code, 404, response.text)
        self.assertFalse(self.writes)

    async def test_native_account_changed_during_write_preflight_prevents_mutation(self):
        body = self.body((await self.read())["revision"])

        def switch_account():
            self.wires["alpha"].account_id = "different-account"

        self.after_read = switch_account
        response = await self.a.patch(self.path, json=body)
        self.sanitized(response)
        self.assertIn(response.status_code, (404, 409), response.text)
        self.assertFalse(self.writes)
        self.assertFalse(self.entry.manager.connected)

    async def test_both_native_clients_switching_after_write_cannot_confirm_receipt(self):
        body = self.body((await self.read())["revision"])

        def switch_after_write():
            if self.writes:
                self.wires["alpha"].account_id = self.readers[-1].account_id = "different-account"

        self.after_read = switch_after_write
        response = await self.a.patch(self.path, json=body)
        self.sanitized(response)
        self.assertIn(response.status_code, (404, 409), response.text)
        self.assertFalse(self.entry.manager.connected)
        with self.app.state.repository.db() as db:
            row = db.execute(
                "SELECT state FROM central_operations WHERE operation_id=?", (body["operationId"],)
            ).fetchone()
        self.assertEqual(row["state"], "unknown")
        self.assertEqual(len(self.writes), 1)

    async def test_configuration_changes_and_native_conflicts_never_overwrite_a_peer(self):
        body = self.body((await self.read())["revision"])
        self.config = config_read(version=NEXT_VERSION)
        await self.submit(body, "rejected")
        self.assertFalse(self.writes)
        self.write_error = {
            "code": -32600,
            "message": f"private-fixture {HOME}/config.toml",
            "data": {"config_write_error_code": "configVersionConflict"},
        }
        fresh = self.body((await self.read())["revision"])
        await self.submit(fresh, "rejected")
        await self.submit(fresh, "rejected")
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.writes[0]["expectedVersion"], NEXT_VERSION)

    async def test_proxy_failure_is_sanitized_and_unknown_dispatch_never_replays(self):
        self.read_error = {"code": -32601, "message": f"private-fixture {HOME}/config.toml"}
        unavailable = await self.read()
        self.assertEqual(unavailable["reason"], "unsupported")
        self.assertFalse(unavailable["writable"])
        self.assertIsNone(unavailable["revision"])
        self.read_error = None
        revision = (await self.read())["revision"]
        body = self.body(revision)
        self.write_error = {"code": -32600, "message": f"private-fixture {HOME}/config.toml"}
        receipt = await self.submit(body, "unknown")
        self.assertEqual(await self.submit(body, "unknown"), receipt)
        unresolved = await self.a.get(self.base + "/operation-history", params={"state": "unknown"})
        self.assertEqual(unresolved.json()["items"], [receipt])
        self.assertEqual((await self.a.get(self.base + "/operations")).json()["items"], [])
        reopened = await self.read()
        self.assertEqual(reopened["revision"], revision)
        self.assertEqual(reopened["pendingOperationId"], body["operationId"])
        self.assertEqual((await self.read())["pendingOperationId"], body["operationId"])
        another = await self.a.patch(self.path, json=self.body(revision))
        self.assertEqual(another.status_code, 409)
        self.assertEqual(another.json()["phase"], "before_dispatch")
        self.assertIn("此环境有待核对的计划工具设置", another.text)
        self.assertEqual(len(self.writes), 1)
        reviewed = await self.a.post(self.base + "/operations/" + body["operationId"] + "/review")
        self.assertTrue(reviewed.json()["reviewed"])
        self.assertIsNone((await self.read())["pendingOperationId"])
        self.assertEqual(len(self.writes), 1)
        self.write_error = None
        await self.submit(self.body(revision))
        self.assertEqual(len(self.writes), 2)

    async def test_pending_operation_is_private_to_authorized_owner_and_target(self):
        body = self.body((await self.read())["revision"])
        self.write_error = {"code": -32600, "message": "unknown outcome"}
        await self.submit(body, "unknown")
        forged = await self.a.get(self.path, params=self.query, headers={"X-RC-Device": "other"})
        self.assertEqual(forged.status_code, 401)
        unauthorized = await self.b.get(self.path, params=self.query)
        self.assertEqual(unauthorized.status_code, 404)
        beta = self.ids[1]
        other = await self.a.get(
            f"/api/v2/targets/{beta}/plan-tool", params={"epoch": self.runtime.active[beta].manager.epoch}
        )
        self.assertIsNone(other.json()["pendingOperationId"])
        for response in (other, forged, unauthorized):
            self.assertNotIn(body["operationId"], response.text)
        self.assertEqual((await self.read())["pendingOperationId"], body["operationId"])
        self.assertEqual(len(self.writes), 1)

    async def check_hidden_unknown(self, *, accountless):
        if accountless:
            self.wires["alpha"].account_type = None
        revision = (await self.read())["revision"]
        body = self.body(revision)
        self.write_error = {"code": -32600, "message": "unknown outcome"}
        await self.submit(body, "unknown")
        self.write_error = None
        if accountless:
            await self.reconnect(account_type=None)
        else:
            await self.reconnect(account_id="another-account")
        record = self.base + "/operations/" + body["operationId"]
        self.assertEqual((await self.a.get(record)).status_code, 404)
        self.assertEqual((await self.a.post(record + "/review")).status_code, 404)
        self.assertEqual((await self.a.patch(self.path, json=body)).status_code, 404)
        self.assertEqual((await self.a.get(self.base + "/operation-history")).json()["items"], [])
        self.assertIsNone((await self.read())["pendingOperationId"])
        await self.submit(self.body(revision), "rejected")
        fresh = (await self.read())["revision"]
        self.assertNotEqual(fresh, revision)
        unconfirmed = await self.a.patch(self.path, json={**self.body(fresh), "confirmed": False})
        self.assertEqual(unconfirmed.status_code, 422)
        self.assertEqual(len(self.writes), 1)
        await self.submit(self.body(fresh))
        self.assertEqual(len(self.writes), 2)

    async def test_reconnected_accountless_owner_can_only_edit_from_fresh_settings(self):
        await self.check_hidden_unknown(accountless=True)

    async def test_changed_native_account_can_only_edit_from_fresh_settings(self):
        await self.check_hidden_unknown(accountless=False)

    async def test_same_native_account_after_reconnect_must_still_review_unknown(self):
        body = self.body((await self.read())["revision"])
        self.write_error = {"code": -32600, "message": "unknown outcome"}
        receipt = await self.submit(body, "unknown")
        self.write_error = None
        await self.reconnect()
        record = self.base + "/operations/" + body["operationId"]
        self.assertEqual((await self.a.get(record)).json(), receipt)
        reopened = await self.read()
        self.assertEqual(reopened["pendingOperationId"], body["operationId"])
        fresh = self.body(reopened["revision"])
        self.assertEqual((await self.a.patch(self.path, json=fresh)).status_code, 409)
        self.assertEqual(len(self.writes), 1)
        self.assertTrue((await self.a.post(record + "/review")).json()["reviewed"])
        await self.submit(fresh)
        self.assertEqual(len(self.writes), 2)

    async def test_in_flight_write_blocks_other_accounts_until_terminal(self):
        body = self.body((await self.read())["revision"])
        await self.submit(body)
        with self.app.state.operation_journal.execution() as executor:
            for same_account in (True, False):
                if not same_account:
                    await self.reconnect(account_id="another-account")
                for state in ("submitting", "awaiting_confirmation"):
                    with self.app.state.repository.db(write=True) as db:
                        db.execute(
                            "UPDATE central_operations SET state=?,executor_id=? WHERE operation_id=?",
                            (state, executor, body["operationId"]),
                        )
                    fresh = await self.read()
                    self.assertEqual(
                        fresh["pendingOperationId"], body["operationId"] if same_account else None
                    )
                    response = await self.a.patch(self.path, json=self.body(fresh["revision"], False))
                    self.assertEqual(response.status_code, 409, response.text)
                    self.assertEqual(response.json()["phase"], "before_dispatch")
        self.assertEqual(len(self.writes), 1)
