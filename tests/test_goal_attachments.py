"""Goal attachments through the HTTP API and native RPC reader, with a synthetic filesystem."""

import json
from time import time
from unittest.mock import patch
from uuid import UUID, uuid4

from catalog_fixture import CatalogFixture
from codex_rc.goal_files import GoalFileError
from codex_rc.server.goal_attachments import GoalAttachments
from codex_rc.server.operation_journal import OperationJournal, OperationScope
from plan_fixture import install_plan_wire, native_goal
from test_goal_files import GoalFileRpc
from test_plan_proposals import event, plan, turn
from test_sessions import T

LONG = "目标😀\n" * 1000 + "验"


class GoalAttachmentTests(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.manager = self.runtime.active[self.ids[0]].manager
        self.wire = self.wires["alpha"]
        native = install_plan_wire(self, self.wire)
        self.fs = GoalFileRpc()
        self.manager.rpc.codex_home = self.fs.codex_home
        self.competing_goal = None
        self.notify_change = True

        async def send(raw):
            msg = json.loads(raw)
            method = msg.get("method", "")
            if not method.startswith("fs/"):
                return await native.send(raw)
            params = msg["params"]
            self.wire.calls.append((method, params))
            result = self.fs.respond(method, params)
            if method == "fs/writeFile" and self.competing_goal:
                self.wire.goal = self.competing_goal
                if self.notify_change:
                    await self.wire.q.put(json.dumps(event("thread/goal/updated", goal=self.wire.goal)))
            await self.wire.q.put(json.dumps({"id": msg["id"], "result": result}))

        self.enterContext(patch.object(self.wire, "send", send))
        self.base = f"/api/v2/targets/{self.ids[0]}/threads/{T}"
        response = await self.a.post(self.base + "/resume", json=self.body())
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.state = self.manager.require(T)
        self.wire.calls.clear()

    async def asyncTearDown(self):
        self.assertFalse(any(method.startswith("turn/") for method, _ in self.wire.calls))

    def body(self, **values):
        return {"connectionEpoch": self.manager.epoch, "operationId": str(uuid4()), **values}

    def create(self, **values):
        return self.body(change="create", objective=LONG, useAttachment=True, **values)

    def change(self, action, goal, **values):
        return self.body(
            change=action, expectedUpdatedAt=goal["updatedAt"], expectedRevision=goal["revision"], **values
        )

    def calls(self, method):
        return [params for name, params in self.wire.calls if name == method]

    async def submit(self, body, expected="confirmed", path="/goal"):
        response = await self.a.patch(self.base + path, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], expected, response.text)
        self.assertNotIn(self.fs.codex_home, response.text)
        self.assertNotIn("目标😀", response.text)
        return response.json()

    async def details(self):
        response = await self.a.get(self.base + "/details", params={"section": "goal"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn(self.fs.codex_home, response.text)
        return response.json()

    async def goal(self):
        return (await self.details())["goal"]["goal"]

    async def test_only_explicit_long_objectives_can_request_a_file(self):
        boundary = "😀" * 4000
        direct = self.body(change="create", objective=boundary)
        for invalid in (
            self.body(change="create", objective=LONG),
            {**self.create(), "useAttachment": False},
            {**self.create(), "useAttachment": "true"},
            {**self.create(), "objective": "x" * 30001},
            {**direct, "useAttachment": True},
            {**direct, "useAttachment": False},
            {**direct, "useAttachment": None},
            self.body(change="pause", expectedUpdatedAt=1, useAttachment=True),
        ):
            response = await self.a.patch(self.base + "/goal", json=invalid)
            self.assertEqual(response.status_code, 422)
        self.assertFalse(self.calls("thread/goal/set"))
        await self.submit(direct)
        self.assertEqual(self.wire.goal["objective"], boundary)
        self.assertEqual((await self.goal())["objective"], boundary)
        self.assertFalse(any(name.startswith("fs/") for name, _ in self.wire.calls))

    async def test_no_native_home_means_no_oversized_fallback_or_implicit_directory(self):
        self.manager.rpc.codex_home = None
        self.assertFalse((await self.details())["goal"]["attachmentSupported"])
        await self.submit(self.create(), "rejected")
        self.assertFalse(self.calls("thread/goal/set"))
        self.assertFalse(any(name.startswith("fs/") for name, _ in self.wire.calls))

    async def test_plan_to_goal_round_trip_uses_one_short_native_reference(self):
        await self.submit(
            self.body(collaborationMode="plan", expectedModeRevision=self.state.collaboration.revision),
            path="/settings",
        )
        self.state.apply(event("turn/started", turn=turn("discussion", status="inProgress")))
        self.state.apply(event("item/completed", turnId="discussion", item=plan(LONG)))
        self.state.apply(event("turn/completed", turn=turn("discussion")))
        self.state.apply(event("thread/status/changed", status={"type": "idle"}))
        proposal = self.state.proposals.proposal
        previous = self.state.collaboration.revision
        await self.submit(
            self.body(
                collaborationMode="default",
                expectedModeRevision=previous,
                expectedProposalRevision=proposal["revision"],
            ),
            path="/settings",
        )
        create = self.create(
            expectedModeRevision=self.state.collaboration.revision,
            expectedSwitchRevision=previous,
            expectedProposalRevision=proposal["revision"],
        )
        receipt = await self.submit(create)
        self.assertEqual(await self.submit(create), receipt)
        conflict = await self.a.patch(self.base + "/goal", json={**create, "objective": LONG + "!"})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(len(self.calls("fs/createUniqueDirectory")), 1)
        self.assertEqual(len(self.calls("fs/writeFile")), 1)
        (path,) = self.fs.files
        self.assertEqual(self.fs.files[path], LONG.encode())
        directory = self.fs.path(path).parent.name
        self.assertEqual(UUID(directory).version, 4)
        self.assertEqual(path, f"{self.fs.codex_home}/attachments/{directory}/goal-objective.md")
        reference = f"Read the Codex goal objective file at {path} before continuing."
        self.assertEqual(
            self.calls("thread/goal/set"), [{"threadId": T, "objective": reference, "origin": "user"}]
        )
        details = await self.details()
        self.assertEqual(details["adoptedProposal"], proposal)
        self.assertTrue(details["goal"]["attachmentSupported"])
        goal = details["goal"]["goal"]
        self.assertEqual(goal["attachment"], "file")
        self.assertEqual(goal["objective"], LONG)
        self.assertEqual(await self.goal(), goal)

    async def test_edit_claims_another_file_and_keeps_status_controls_working(self):
        await self.submit(self.create())
        first = await self.goal()
        (original,) = self.fs.files
        revised = "😀" * 30000
        await self.submit(self.change("edit", first, objective=revised, useAttachment=True))
        self.assertEqual(len(self.fs.files), 2)
        self.assertEqual(self.fs.files[original], LONG.encode())
        self.assertIn(revised.encode(), self.fs.files.values())
        current = await self.goal()
        self.assertEqual(current["objective"], revised)
        self.assertNotEqual(current["revision"], first["revision"])
        await self.submit(self.change("clear", first), "rejected")
        for action, status in (("pause", "paused"), ("resume", "active")):
            await self.submit(self.change(action, current))
            current = await self.goal()
            self.assertEqual(current["status"], status)
            self.assertEqual(current["objective"], revised)
        await self.submit(self.change("clear", current))
        self.assertIsNone(await self.goal())
        self.assertEqual(len(self.calls("fs/writeFile")), 2)

    async def test_changed_and_missing_file_fail_closed_but_pause_and_clear_remain_available(self):
        await self.submit(self.create())
        (path,) = self.fs.files
        tampered = b"X" * len(self.fs.files[path])
        self.fs.files[path] = tampered
        goal = await self.goal()
        self.assertEqual(goal["attachment"], "unavailable")
        self.assertEqual(goal["objective"], "")
        await self.submit(self.change("edit", goal, objective="replace"), "rejected")
        await self.submit(self.change("pause", goal))
        del self.fs.files[path]
        paused = await self.goal()
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["attachment"], "unavailable")
        await self.submit(self.change("resume", paused), "rejected")
        await self.submit(self.change("clear", paused))
        self.assertEqual(len(self.calls("thread/goal/set")), 2)
        self.assertIsNone(self.wire.goal)

    async def test_untrusted_native_reference_never_touches_a_file(self):
        path = f"{self.fs.codex_home}/attachments/{uuid4()}/goal-objective.md"
        self.fs.files[path] = LONG.encode()
        reference = f"Read the Codex goal objective file at {path} before continuing."
        for fields in ({}, {"useAttachment": True}):
            request = self.body(change="create", objective=reference, **fields)
            response = await self.a.patch(self.base + "/goal", json=request)
            self.assertEqual(response.status_code, 422)
        self.wire.goal = native_goal(objective=reference)
        response = await self.b.get(self.base + "/details", params={"section": "goal"})
        self.assertEqual(response.status_code, 404)
        goal = await self.goal()
        self.assertEqual(goal["attachment"], "unavailable")
        self.assertEqual(goal["objective"], "")
        self.assertFalse(any(name.startswith("fs/") for name, _ in self.wire.calls))
        self.assertFalse(self.calls("thread/goal/set"))

    async def test_oversized_native_reference_is_hidden_before_clipping(self):
        reference = (
            f"Read the Codex goal objective file at {self.fs.codex_home}/{'x' * 4000} before continuing."
        )
        self.wire.goal = native_goal(objective=reference)
        goal = await self.goal()
        self.assertEqual(goal["attachment"], "unavailable")
        self.assertEqual(goal["objective"], "")
        self.assertIsNone(goal["updatedAt"])
        self.assertFalse(any(name.startswith("fs/") for name, _ in self.wire.calls))

    async def test_file_changes_require_revision_even_for_same_second_clear(self):
        await self.submit(self.create())
        first = await self.goal()
        await self.submit(self.change("edit", first, objective=LONG + " changed", useAttachment=True))
        second = await self.goal()
        self.assertEqual(first["updatedAt"], second["updatedAt"])
        self.assertNotEqual(first["revision"], second["revision"])
        for action in ("pause", "clear"):
            await self.submit(self.body(change=action, expectedUpdatedAt=first["updatedAt"]), "rejected")
        self.assertFalse(self.calls("thread/goal/clear"))
        self.assertEqual(await self.goal(), second)
        await self.submit(self.change("edit", second, objective="Short objective"))
        short = await self.goal()
        self.assertIsNone(short["attachment"])
        await self.submit(
            self.body(
                change="edit", expectedUpdatedAt=short["updatedAt"], objective=LONG, useAttachment=True
            ),
            "rejected",
        )
        self.assertEqual(len(self.calls("fs/writeFile")), 2)
        self.assertEqual(await self.goal(), short)
        # Timestamp-only requests from older clients still work for plain short goals.
        await self.submit(self.body(change="clear", expectedUpdatedAt=short["updatedAt"]))

    async def test_another_goal_during_file_write_prevents_start_and_replay(self):
        await self.check_competing_goal()

    async def test_confirmed_receipt_survives_new_device_and_stable_account_only(self):
        create = self.create()
        await self.submit(create)
        target = self.ids[0]
        reference = self.wire.goal["objective"]
        app = self.app.state
        original = await app.operation_executor.scope(self.identity, target)
        with app.repository.db() as db:
            row = db.execute(
                "SELECT * FROM central_operations WHERE target_id=? AND operation_id=?",
                (target, create["operationId"]),
            ).fetchone()
            self.assertNotIn(LONG, str(dict(row)))
            self.assertNotIn(self.fs.codex_home, str(dict(row)))
        token = str(uuid4())
        app.repository.issue(self.identity.user_id, "hash", app.auth.digest(token), time() + 60)
        second = app.auth.identity(token)
        self.assertNotEqual(self.identity.device_id, second.device_id)
        journal = OperationJournal(self.runtime.registry, app.operation_journal.key)
        stable = OperationScope(original.account, "new-epoch")

        async def read(environment=target, thread=T, account=stable):
            files = GoalAttachments(journal, second, environment, thread, account, self.fs)
            return await files.read(reference, before_send=lambda: None)

        self.assertEqual(await read(), LONG)
        self.fs.calls.clear()
        for changes in (
            {"environment": self.ids[1]},
            {"thread": "another-thread"},
            {"account": OperationScope(None, stable.epoch)},
            {"account": OperationScope("connection:another", stable.epoch)},
        ):
            with self.assertRaises(GoalFileError):
                await read(**changes)
        with patch.object(self.fs, "codex_home", "/other-home"):
            with self.assertRaises(GoalFileError):
                await read()
        with patch.object(journal, "key", b"x" * 32):
            with self.assertRaises(GoalFileError):
                await read()
        self.assertFalse(self.fs.calls)

    async def test_usage_advances_during_file_read_within_same_native_second(self):
        await self.submit(self.create())
        original = await self.goal()
        self.wire.calls.clear()
        invoke = self.manager.rpc.call

        async def advance(method, *args, **kwargs):
            result = await invoke(method, *args, **kwargs)
            if method == "fs/readFile":
                self.wire.goal.update(tokensUsed=955, timeUsedSeconds=2)
            return result

        with patch.object(self.manager.rpc, "call", advance):
            current = await self.goal()
        self.assertEqual(current, {**original, "tokensUsed": 955, "timeUsedSeconds": 2})
        self.assertEqual(len(self.calls("thread/goal/get")), 2)
        self.assertEqual(len(self.calls("fs/readFile")), 1)
        self.assertFalse(self.calls("thread/goal/set"))

    async def test_idle_replacement_rechecks_after_both_file_operations_and_never_starts(self):
        await self.submit(self.create())
        goal = await self.goal()
        self.wire.calls.clear()
        self.wire.queue_items = []
        self.wire.failed_turn = turn("old")
        change = self.change("edit", goal, objective=LONG + "2", useAttachment=True, replaceIfIdle=True)
        await self.submit(change)
        await self.submit(change)
        self.assertEqual(len(self.calls("fs/writeFile")), 1)
        self.assertEqual(len(self.calls("thread/goal/set")), 1)
        self.assertEqual(len(self.calls("thread/goal/get")), 2)
        self.assertEqual(len(self.calls("thread/queue/list")), 2)
        self.assertEqual(len(self.calls("thread/read")), 2)
        self.assertFalse(self.calls("thread/goal/clear"))
        self.assertEqual((await self.goal())["objective"], LONG + "2")

    async def test_idle_replacement_rejects_queued_input_during_file_read(self):
        await self.submit(self.create())
        goal = await self.goal()
        self.wire.calls.clear()
        self.wire.queue_items = []
        self.wire.failed_turn = turn("old")
        invoke = self.manager.rpc.call

        async def enqueue(method, *args, **kwargs):
            result = await invoke(method, *args, **kwargs)
            if method == "fs/readFile":
                self.wire.queue_items.append({"id": "late"})
            return result

        with patch.object(self.manager.rpc, "call", enqueue):
            await self.submit(self.change("edit", goal, objective="new", replaceIfIdle=True), "rejected")
        self.assertEqual(len(self.calls("thread/queue/list")), 2)
        self.assertFalse(self.calls("thread/goal/set"))
        self.assertEqual(await self.goal(), goal)

    async def test_new_native_goal_during_file_read_invalidates_display(self):
        await self.check_new_goal_during_read(notify=True)

    async def test_silent_native_goal_change_during_file_read_invalidates_display(self):
        await self.check_new_goal_during_read(notify=False)

    async def check_new_goal_during_read(self, *, notify):
        await self.submit(self.create())
        invoke = self.manager.rpc.call

        async def replace(method, *args, **kwargs):
            result = await invoke(method, *args, **kwargs)
            if method == "fs/readFile":
                self.wire.goal = native_goal(objective="Changed")
                if notify:
                    self.state.apply(event("thread/goal/updated", goal=self.wire.goal))
            return result

        with patch.object(self.manager.rpc, "call", replace):
            stale = await self.details()
        self.assertIsNone(stale["goal"])
        self.assertNotIn(LONG, str(stale))
        self.assertEqual((await self.goal())["objective"], "Changed")

    async def test_failed_file_readback_never_sets_goal_or_rewrites_on_retry(self):
        create = self.create()
        respond = self.fs.respond

        def corrupt(method, params):
            if method == "fs/readFile":
                return {"dataBase64": "invalid"}
            return respond(method, params)

        with patch.object(self.fs, "respond", corrupt):
            await self.submit(create, "rejected")
        await self.submit(create, "rejected")
        self.assertEqual(len(self.calls("fs/writeFile")), 1)
        self.assertFalse(self.calls("thread/goal/set"))
        self.assertIsNone(await self.goal())

    async def test_goal_is_rechecked_after_file_write_even_without_a_notification(self):
        self.notify_change = False
        await self.check_competing_goal()

    async def check_competing_goal(self):
        self.competing_goal = native_goal(objective="Created on a different device")
        create = self.create()
        receipt = await self.submit(create, "rejected")
        self.assertEqual(await self.submit(create, "rejected"), receipt)
        self.assertEqual(len(self.calls("fs/writeFile")), 1)
        self.assertFalse(self.calls("thread/goal/set"))
        self.assertEqual(self.wire.goal, self.competing_goal)
