"""ASGI and synthetic App Server regressions for per-device workspace discovery."""

import asyncio
import json
from time import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient

import test_catalog_events
from catalog_fixture import CatalogFixture
from browser_client import COOKIE
from codex_rc.domain import Conflict
from codex_rc.rpc import RpcError
from plan_fixture import install_plan_wire, native_settings
from test_personal_sync import APPEARANCE, MENU_ORDER, SETTINGS
from test_sessions import APPROVAL, T


async def until(predicate, timeout=3):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


def approval():
    return {
        "id": 7,
        "method": APPROVAL,
        "params": {
            "threadId": T,
            "turnId": "turn",
            "itemId": "command",
            "command": "printf fixture",
            "cwd": "/fixture",
            "availableDecisions": ["decline"],
        },
    }


def resolved():
    return {"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 7}}


class Workspace:
    def __init__(self, fixture, client, *, outgoing=None):
        self.incoming = asyncio.Queue()
        self.outgoing = outgoing if outgoing is not None else asyncio.Queue()
        token = client.cookies.get(COOKIE)
        identity = fixture.app.state.auth.identity(token)
        protocols = ["codex-rc-v2", "device." + identity.device_id]
        scope = test_catalog_events.CatalogEventTests.events_scope(fixture, client, subprotocols=protocols)
        self.incoming.put_nowait({"type": "websocket.connect"})
        self.task = asyncio.create_task(fixture.app(scope, self.incoming.get, self.outgoing.put))
        fixture.addAsyncCleanup(self.close)

    async def close(self):
        self.incoming.put_nowait({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self.task, 4)

    async def event(self, event_type="targets.changed", accept=lambda _: True):
        async with asyncio.timeout(4):
            while True:
                msg = await self.outgoing.get()
                if msg["type"] == "websocket.close":
                    raise AssertionError(msg["code"])
                if msg["type"] == "websocket.send":
                    frame = json.loads(msg["text"])
                    if frame["type"] == event_type and accept(frame):
                        return frame

    def subscribe(self, entry, sequence, *, epoch=None, thread=T, recovery=False):
        payload = {
            "type": "transcript.subscribe",
            "subscription": sequence,
            "scope": {"target": entry.target, "epoch": epoch or entry.manager.epoch, "threadId": thread},
        }
        if recovery:
            payload["transcriptRecoveryV1"] = True
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(payload)})

    def ping(self, sequence):
        payload = {"type": "workbench.ping", "sequence": sequence}
        self.incoming.put_nowait({"type": "websocket.receive", "text": json.dumps(payload)})


class RuntimeEvents(CatalogFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.alpha, self.beta = [self.runtime.active[target] for target in self.ids]
        self.root = f"/api/v2/targets/{self.alpha.target}"
        self.wire = self.wires["alpha"]

    async def test_visibility_is_device_bound_and_released(self):
        service = self.app.state.notifications
        a, b = Workspace(self, self.a), Workspace(self, self.a)
        await a.event()
        await b.event()

        async def report(ws, visible):
            ws.incoming.put_nowait(
                {
                    "type": "websocket.receive",
                    "text": json.dumps(dict(type="workbench.visibility", visible=visible)),
                }
            )
            ws.ping(1)
            await ws.event("workbench.pong")

        def present():
            return service.foreground(self.identity.user_id, self.identity.device_id)

        self.assertFalse(present())
        await report(a, True)
        await report(b, True)
        await report(a, False)
        self.assertTrue(present())
        self.assertFalse(service.foreground(self.identity.user_id, "other"))
        with patch("codex_rc.server.notifications.monotonic", return_value=10**15):
            self.assertFalse(present())
        await b.close()
        self.assertFalse(present())

    def peer(self):
        token = "second-workspace-fixture"
        self.app.state.repository.issue(
            self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600
        )
        client = AsyncBrowserClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        )
        self.addAsyncCleanup(client.aclose)
        return client

    async def subscribe(self, client):
        stream = Workspace(self, client)
        self.assertEqual(set((await stream.event())["targets"]), set(self.ids))
        return stream

    async def test_pin_change_updates_only_its_target_on_both_owner_devices(self):
        peer = self.peer()
        streams = [await self.subscribe(client) for client in (self.a, peer)]
        path = self.root + "/preferences"
        current = (await self.a.get(path)).json()
        saved = await self.a.patch(
            path,
            json=dict(
                connectionEpoch=current["epoch"],
                scope=current["scope"],
                revision=current["revision"],
                data={"pins": [T]},
            ),
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        for stream in streams:
            updated = await stream.event(
                accept=lambda msg: msg["targets"][self.alpha.target]["preferencesRevision"] == 1
            )
            self.assertEqual(updated["targets"][self.beta.target]["preferencesRevision"], 0)
        self.assertEqual((await peer.get(path)).json()["data"]["pins"], [T])

    async def expect_no_appearance_update(self, stream):
        # The send loop answers probes before publishing invalidations.
        # Two replies ensure that a full loop has completed since the save.
        async with asyncio.timeout(4):
            for sequence in (5, 6):
                stream.ping(sequence)
                while True:
                    message = await stream.outgoing.get()
                    self.assertEqual(message["type"], "websocket.send")
                    frame = json.loads(message["text"])
                    self.assertNotEqual(frame["type"], "mutes.changed")
                    if frame["type"] == "workbench.pong":
                        self.assertEqual(frame["sequence"], sequence)
                        break

    async def test_shortcut_order_syncs_to_both_devices_without_invalidating_reminders(self):
        peer = self.peer()
        streams = [await self.subscribe(client) for client in (self.a, peer)]
        other = Workspace(self, self.b)
        await other.event()
        await self.attached()

        async def save(client, revision, actions, status=200, **extra):
            settings = dict(SETTINGS, sessionMenuActions=actions, **extra)
            response = await client.put(APPEARANCE, json=dict(revision=revision, settings=settings))
            self.assertEqual(response.status_code, status, response.text)

        async def expect_revision(revision):
            expected = {"type": "mutes.changed", "schemaVersion": 2, "revision": revision}
            for stream in streams:
                self.assertEqual(await stream.event("mutes.changed"), expected)

        default = ["plan", "goal", "children", "copyResume"]
        ordered = list(reversed(default))
        service = self.app.state.notifications
        with patch.object(service, "mutes_changed", wraps=service.mutes_changed) as notify:
            await save(self.a, 0, default, sessionMenuOrder=MENU_ORDER)
            await self.expect_no_appearance_update(streams[0])
            await save(peer, 1, ordered)
            await expect_revision(2)
            await save(self.a, 1, [], 409)
            self.assertEqual((await self.a.get(APPEARANCE)).json()["settings"]["sessionMenuActions"], ordered)
            await save(self.a, 2, ordered)
            await self.expect_no_appearance_update(streams[1])
            order = list(reversed(MENU_ORDER))
            await save(peer, 3, ordered, sessionMenuOrder=order)
            await expect_revision(4)
            await save(self.a, 3, [], 409, sessionMenuOrder=MENU_ORDER)
            await save(self.a, 4, [])
            await expect_revision(5)
            current = (await peer.get(APPEARANCE)).json()["settings"]
            self.assertEqual(current["sessionMenuActions"], [])
            self.assertEqual(current["sessionMenuOrder"], order)
            await save(self.a, 5, [], planStageOrder="forward")
            await expect_revision(6)
            current = (await peer.get(APPEARANCE)).json()["settings"]
            self.assertEqual(current["planStageOrder"], "forward")
            await save(peer, 6, [], chatSwipeLeft="menu")
            await expect_revision(7)
            await save(self.a, 6, [], 409, chatSwipeLeft="plan", chatButtons=[])
            await save(self.a, 7, [], chatButtons=[])
            await expect_revision(8)
            current = (await peer.get(APPEARANCE)).json()["settings"]
            self.assertEqual(current["chatSwipeLeft"], "menu")
            self.assertEqual(current["chatButtons"], [])
            self.assertEqual(current["planStageOrder"], "forward")
            await save(peer, 8, [], chatButtons=[])
            await self.expect_no_appearance_update(streams[0])
            notify.assert_not_called()

            # One combined settings write must retire only the changed mute.
            await save(
                peer,
                9,
                ["goal"],
                sessionMenuOrder=MENU_ORDER,
                mutedSessions=[dict(target=self.alpha.target, threadId=T)],
            )
            await expect_revision(10)
            notify.assert_called_once()
            self.assertEqual(notify.call_args.args[1], {(self.alpha.target, T)})
        await self.expect_no_appearance_update(other)

    async def test_mute_changes_reach_only_the_owners_devices_without_revealing_sessions(self):
        peer = self.peer()
        first = await self.subscribe(self.a)
        second = await self.subscribe(peer)
        other = Workspace(self, self.b)
        await other.event()
        path = "/api/v2/appearance"
        settings = dict(
            theme="dark",
            chatWidth=90,
            statusFields=[],
            renderAllMessages=False,
            autoInteractionPopup=True,
            terminalPasteEnter=True,
            confirmSystemPaste=True,
            mutedSessions=[dict(target=self.alpha.target, threadId=T)],
        )

        async def save(client, revision, status=200):
            response = await client.put(path, json=dict(revision=revision, settings=settings))
            self.assertEqual(response.status_code, status, response.text)

        async def expect_revision(revision):
            expected = {"type": "mutes.changed", "schemaVersion": 2, "revision": revision}
            for stream in (first, second):
                self.assertEqual(await stream.event("mutes.changed"), expected)

        await save(self.a, 0)
        await expect_revision(1)
        self.assertEqual(
            (await peer.get(path)).json()["settings"]["mutedSessions"], settings["mutedSessions"]
        )
        settings["theme"] = "light"
        await save(peer, 1)
        settings["mutedSessions"] = []
        await save(self.a, 1, 409)
        # Neither a theme change nor a rejected stale edit should invalidate mutes.
        await self.expect_no_appearance_update(first)
        await save(peer, 2)
        await expect_revision(3)
        await self.expect_no_appearance_update(other)

    async def attached(self):
        await until(
            lambda: all(
                T in e.manager.states and e.manager.states[T].attached for e in (self.alpha, self.beta)
            )
        )

    async def test_slow_device_burst_preserves_approval_and_reconnect_snapshot(self):
        blocked = asyncio.Event()
        release = asyncio.Event()

        class SlowSink(asyncio.Queue):
            async def put(self, message):
                if message["type"] == "websocket.send" and "transcript.live" in message["text"]:
                    blocked.set()
                    await release.wait()
                await super().put(message)

        slow = Workspace(self, self.a, outgoing=SlowSink())
        self.addCleanup(release.set)
        await slow.event()
        peer = await self.subscribe(self.peer())
        await self.attached()
        slow.subscribe(self.alpha, 1)
        await asyncio.wait_for(blocked.wait(), 2)
        peer.subscribe(self.alpha, 1)
        await peer.event("transcript.live")
        manager = self.alpha.manager
        state = manager.states[T]
        state.absorb_turn({"id": "turn", "status": "inProgress", "items": []})
        for _ in range(256):
            manager.event(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": T, "turnId": "turn", "itemId": "reply", "delta": "x"},
                },
                manager.last_seq + 1,
            )
        manager.event(approval(), manager.last_seq + 1)
        self.assertTrue(manager.watchers)
        self.assertTrue(all(q.maxsize == 1 and q.qsize() <= 1 for q in manager.watchers))
        await peer.event(
            accept=lambda f: f["targets"][self.alpha.target]["revision"] == manager.last_control_seq
        )
        self.assertFalse(self.beta.manager.states[T].pending)
        self.assertEqual(len(state.pending), 1)
        self.assertFalse(release.is_set())
        release.set()
        await slow.close()
        replacement = await self.subscribe(self.a)
        replacement.subscribe(self.alpha, 1)
        snapshot = await replacement.event("transcript.live")
        self.assertTrue(snapshot["reset"])
        self.assertIn("x" * 256, json.dumps(snapshot))
        pending = (await self.a.get(self.root + "/pending")).json()
        self.assertEqual(pending["items"][0]["pendingCount"], 1)
        self.assertFalse(self.wire.responses)

    async def test_two_devices_share_subscription_and_terminal_resolution(self):
        peer = self.peer()
        streams = [await self.subscribe(client) for client in (self.a, peer)]
        await self.attached()
        for stream in streams:
            stream.subscribe(self.alpha, 1)
            self.assertTrue((await stream.event("transcript.live"))["reset"])
        for wire in self.wires.values():
            self.assertEqual(sum(method == "thread/resume" for method, _ in wire.calls), 1)
            for _ in range(2):
                await wire.q.put(json.dumps(approval()))
        await until(lambda: all(e.manager.states[T].pending for e in (self.alpha, self.beta)))
        indexes = [(await client.get(self.root + "/pending")).json() for client in (self.a, peer)]
        self.assertEqual(indexes[0], indexes[1])
        self.assertGreaterEqual(indexes[0]["revision"], self.alpha.manager.last_control_seq)
        self.assertTrue(indexes[0]["complete"])
        self.assertEqual(indexes[0]["items"][0]["pendingCount"], 1)
        for _ in range(2):
            await self.wire.q.put(json.dumps(resolved()))
        await until(lambda: not self.alpha.manager.states[T].pending)
        for stream in streams:
            await stream.event(
                accept=lambda frame: (
                    frame["targets"][self.alpha.target]["revision"] == self.alpha.manager.last_control_seq
                )
            )
        for client in (self.a, peer):
            self.assertEqual((await client.get(self.root + "/pending")).json()["items"], [])
        self.assertEqual(len(self.beta.manager.states[T].pending), 1)
        for wire in self.wires.values():
            self.assertFalse(wire.responses)
            self.assertFalse(any(method.startswith("turn/") for method, _ in wire.calls))

    async def test_plan_toggle_flows_both_ways_without_reloading_the_selected_chat(self):
        native = install_plan_wire(self, self.wire)
        devices = (self.a, self.peer())
        streams = [await self.subscribe(client) for client in devices]
        await self.attached()
        manager = self.alpha.manager
        state = manager.require(T)
        revision = state.collaboration.revision
        self.assertTrue(revision)
        state.put_item("old", {"type": "agentMessage", "id": "reply", "text": "Earlier answer"})
        for stream in streams:
            stream.subscribe(self.alpha, 1)
            first = await stream.event("transcript.live")
            self.assertTrue(first["reset"])
            (turn,) = first["turns"]
            self.assertEqual(turn["id"], "old")
            self.assertEqual(
                [(item["id"], item["type"], item["text"]) for item in turn["items"]],
                [
                    ("proposal", "agentMessage", "Initial proposal"),
                    ("reply", "agentMessage", "Earlier answer"),
                ],
            )
            self.assertEqual(first["collaboration"], {"mode": "default", "revision": revision})
        self.wire.calls.clear()
        for client, mode in zip(devices, ("plan", "default"), strict=True):
            reply = await client.patch(
                self.root + f"/threads/{T}/settings",
                json={
                    "connectionEpoch": manager.epoch,
                    "operationId": str(uuid4()),
                    "collaborationMode": mode,
                    "expectedModeRevision": revision,
                },
            )
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertEqual(reply.json()["state"], "confirmed", reply.text)
            self.assertEqual(native.mode, mode)
            self.assertNotEqual(state.collaboration.revision, revision)
            for stream in streams:
                frame = await stream.event("transcript.live")
                self.assertEqual(
                    frame,
                    {
                        "type": "transcript.live",
                        "schemaVersion": 2,
                        "subscription": 1,
                        "targetId": self.alpha.target,
                        "threadId": T,
                        "epoch": manager.epoch,
                        "reset": False,
                        "turns": [],
                        "collaboration": {"mode": mode, "revision": state.collaboration.revision},
                    },
                )
            # Device two submits the version it actually received, without a
            # separate catalog read or a new native attachment.
            revision = frame["collaboration"]["revision"]
        calls = [method for method, _ in self.wire.calls]
        self.assertEqual(calls.count("thread/settings/update"), 2)
        self.assertFalse(
            set(calls) & {"thread/resume", "thread/turns/list", "thread/items/list", "turn/start"}
        )

        # Native settings changes invalidate a previous write proof even if the
        # selected mode itself did not change.
        settings = {**native_settings("default"), "serviceTier": "priority"}
        await self.wire.q.put(
            json.dumps(
                {"method": "thread/settings/updated", "params": {"threadId": T, "threadSettings": settings}}
            )
        )
        for stream in streams:
            change = await stream.event("transcript.live")
            self.assertFalse(change["reset"])
            self.assertEqual(change["turns"], [])
            self.assertEqual(change["collaboration"]["mode"], "default")
            self.assertNotEqual(change["collaboration"]["revision"], revision)

        await self.wire.q.put(
            json.dumps(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": T, "turnId": "new", "itemId": "new-reply", "delta": "New answer"},
                }
            )
        )
        for stream in streams:
            text = await stream.event("transcript.live")
            self.assertEqual(text["turns"][0]["items"][0]["text"], "New answer")
            self.assertNotIn("collaboration", text)

    async def test_plan_mode_is_private_to_the_authorized_selection_and_connection(self):
        install_plan_wire(self, self.wire)
        install_plan_wire(self, self.wires["beta"])
        stream = await self.subscribe(self.a)
        outsider = Workspace(self, self.b)
        self.assertEqual((await outsider.event())["targets"], {})
        await self.attached()
        alpha = self.alpha.manager.require(T)
        beta = self.beta.manager.require(T)
        self.assertNotEqual(alpha.collaboration.revision, beta.collaboration.revision)

        for socket, seq, scope in (
            (outsider, 1, {}),
            (stream, 1, {"epoch": "previous-connection"}),
            (stream, 2, {"thread": "not-attached"}),
        ):
            socket.subscribe(self.alpha, seq, **scope)
            frame = await socket.event("transcript.live")
            self.assertTrue(frame["reset"])
            self.assertEqual(frame["turns"], [])
            self.assertNotIn("collaboration", frame)

        # Both authorized targets deliberately use the same raw thread ID.
        stream.subscribe(self.beta, 3)
        same_id = await stream.event("transcript.live")
        self.assertEqual(
            same_id["collaboration"], {"mode": "default", "revision": beta.collaboration.revision}
        )
        await self.wire.q.put(
            json.dumps(
                {
                    "method": "thread/settings/updated",
                    "params": {"threadId": T, "threadSettings": native_settings("plan")},
                }
            )
        )
        await until(lambda: alpha.collaboration.mode == "plan")
        invalidation = await stream.event(
            accept=lambda frame: (
                frame["targets"][self.alpha.target]["revision"] == self.alpha.manager.last_control_seq
            )
        )
        self.assertNotIn(alpha.collaboration.revision, json.dumps(invalidation))
        self.assertNotIn("collaboration", json.dumps(invalidation))
        stream.subscribe(self.alpha, 4)
        selected = await stream.event("transcript.live")
        self.assertTrue(selected["reset"])
        self.assertEqual(selected["subscription"], 4)
        self.assertEqual(
            selected["collaboration"], {"mode": "plan", "revision": alpha.collaboration.revision}
        )
        self.assertEqual(beta.collaboration.mode, "default")

    async def test_optional_private_counts_separate_replay_recovery_and_resolution(self):
        m = self.alpha.manager
        request = m.rpc.request

        async def replay(name, params, *args, **kwargs):
            if name == "thread/resume":
                for _ in range(2):
                    await self.wire.q.put(json.dumps(approval()))
            return await request(name, params, *args, **kwargs)

        with patch.object(m.rpc, "request", replay):
            stream = await self.subscribe(self.a)
            await self.attached()
            stream.subscribe(self.alpha, 1)
            await stream.event("transcript.live")
        before = self.app.state.operational_counts()
        self.assertEqual(before["nativeAttachments"], 2)
        self.assertEqual(before["pendingDuringAttach"], 1)
        self.assertEqual(before["resolvedRequests"], 0)
        self.assertEqual(before["transcriptResets"], 1)
        self.assertEqual(before["scanRecoveries"], 0)
        m.scan_failed("rpc_error")
        await m.scan()
        for _ in range(2):
            await self.wire.q.put(json.dumps(resolved()))
        await until(lambda: not m.require(T).pending)
        after = self.app.state.operational_counts()
        self.assertEqual(after["scanRecoveries"], 1)
        self.assertEqual(after["resolvedRequests"], 1)
        self.assertEqual(after["nativeAttachments"], 2)
        await stream.close()
        await self.runtime.close()
        closed = self.app.state.operational_counts()
        self.assertEqual(closed["resolvedRequests"], 1)
        self.assertEqual(closed["onlineTargets"], 0)
        self.assertEqual(closed["eventStreams"], 0)
        self.assertIsNone(m._scan_expiry)
        self.assertIsNone(m._hint_expiry)

    async def test_waiting_send_rechecks_current_membership_and_version(self):
        m = self.alpha.manager
        await m.scan()
        await self.wire.q.put(json.dumps(approval()))
        await until(lambda: m.require(T).pending)
        (key,) = m.require(T).pending
        sent = []
        for revoked in (False, True):
            state = m.require(T)
            async with m.rpc.send_lock:
                reply = asyncio.create_task(
                    m.answer(T, key, "decline", None, before_send=lambda: sent.append(True))
                )
                await until(state.lock.locked)
                if revoked:
                    m.scan_failed("timeout")
                else:
                    update = approval()
                    update["params"]["command"] = "printf changed"
                    await self.wire.q.put(json.dumps(update))
                    await until(lambda: state.pending[key].params["command"] == "printf changed")
            with self.assertRaises(Conflict):
                await reply
        self.assertFalse(sent or self.wire.responses)

    async def test_interruption_waiting_on_native_lock_cannot_use_stale_state(self):
        m = self.alpha.manager
        await m.scan()
        state = m.require(T)
        state.active_turn = "turn"
        sent = []
        async with m.rpc.send_lock:
            task = asyncio.create_task(m.interrupt(T, "turn", before_send=lambda: sent.append(True)))
            await until(state.lock.locked)
            m.scan_failed("rpc_error")
        with self.assertRaises(Conflict):
            await task
        self.assertFalse(sent)
        self.assertFalse(any(method.startswith("turn/") for method, _ in self.wire.calls))

    async def test_bad_page_is_not_a_complete_empty_index_and_valid_empty_retires(self):
        m = self.alpha.manager
        self.assertFalse((await self.a.get(self.root + "/pending")).json()["complete"])
        await m.scan()
        await self.wire.q.put(json.dumps(approval()))
        await until(lambda: m.states[T].pending)
        key = next(iter(m.states[T].pending))
        self.assertIsNone(
            self.runtime.scan_diagnostics(
                self.app.state.auth.identity(self.b.cookies[COOKIE]), self.alpha.target
            )
        )
        for method in ("thread/loaded/list", "thread/list"):
            for malformed in ({}, {"data": None}, {"data": [False]}, {"data": [], "nextCursor": 3}):
                with self.subTest(method=method, malformed=malformed):
                    call = m.rpc.call

                    async def faulty(name, params):
                        return malformed if name == method else await call(name, params)

                    before = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
                    revision = m.catalog_revision
                    with patch.object(m.rpc, "call", faulty):
                        response = await self.a.post(self.root + "/scan")
                    self.assertEqual(response.status_code, 503)
                    current = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
                    self.assertTrue(current["stale"])
                    self.assertEqual(current["lastSuccessAt"], before["lastSuccessAt"])
                    self.assertEqual(current["errorCode"], "invalid_response")
                    self.assertGreater(m.catalog_revision, revision)
                    active = (await self.a.get(self.root + "/active-threads")).json()
                    self.assertFalse(active["loadedComplete"])
                    self.assertEqual(active["loadedIds"], [])
                    index = (await self.a.get(self.root + "/pending")).json()
                    self.assertFalse(index["complete"])
                    self.assertTrue(index["items"][0]["pendingUncertain"])
                    self.assertFalse(index["items"][0]["attached"])
                    self.assertNotIn(key, json.dumps(index))
                    self.assertNotIn("alpha", json.dumps(index))
                    with self.assertRaises(KeyError):
                        m.require(T)
                    await m.scan()
                    self.assertIn(key, m.require(T).pending)
        self.wire.unloaded.add(T)
        await m.scan()
        self.assertFalse(m.states or m.verified)
        index = (await self.a.get(self.root + "/pending")).json()
        self.assertTrue(index["complete"])
        self.assertFalse(index["items"])
        self.wire.unloaded.clear()
        await m.scan()
        self.assertTrue(m.require(T).attached)
        self.assertFalse(m.require(T).pending)
        await self.wire.q.put(json.dumps(approval()))
        await until(lambda: m.require(T).pending)
        await self.wire.q.put(json.dumps(resolved()))
        await until(lambda: not m.require(T).pending)
        self.assertEqual(sum(method == "thread/resume" for method, _ in self.wire.calls), 2)
        self.assertFalse(self.wire.responses)

    async def test_bad_read_then_healthy_recovery_keeps_other_target_live(self):
        m = self.alpha.manager
        request = m.rpc.request
        attempts = 0

        async def broken(name, params, *args, **kwargs):
            nonlocal attempts
            if name == "thread/read":
                attempts += 1
                if attempts == 1:
                    return {}, 1
            return await request(name, params, *args, **kwargs)

        with patch.object(m.rpc, "request", broken):
            await self.subscribe(self.a)
            await until(
                lambda: attempts and T in self.beta.manager.states and self.beta.manager.require(T).attached
            )
            failure = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
            self.assertTrue(failure["stale"])
            self.assertEqual(failure["consecutiveFailures"], 1)
            self.assertIsNotNone(failure["nextRetryAt"])
            self.assertFalse(m.verified)
            self.assertTrue(self.beta.manager.require(T).attached)
            await self.wires["beta"].q.put(json.dumps(approval()))
            await until(lambda: self.beta.manager.require(T).pending)
            await self.attached()
            self.assertEqual(attempts, 2)
            healthy = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
            self.assertFalse(healthy["stale"])
            self.assertIsNone(healthy["errorCode"])
            self.assertIsNone(healthy["nextRetryAt"])
            self.assertEqual(healthy["consecutiveFailures"], 0)
            self.assertEqual(len(self.beta.manager.require(T).pending), 1)

    async def test_last_device_bound_subscription_releases_scans(self):
        for _ in range(3):
            first = await self.subscribe(self.a)
            second = await self.subscribe(self.a)
            await self.attached()
            await until(lambda: self.alpha.scan_task is not None)
            task = self.alpha.scan_task
            await first.close()
            self.assertIs(self.alpha.scan_task, task)
            await second.close()
            await until(lambda: self.alpha.scan_task is None and self.beta.scan_task is None)
            self.assertTrue(task.done())
            self.assertTrue(self.alpha.online)
        self.assertFalse(self.alpha.manager.watchers or self.beta.manager.watchers)

    async def test_foreground_probe_keeps_selection_and_respects_device_revocation(self):
        peer = self.peer()
        identity = self.app.state.auth.identity(peer.cookies[COOKIE])
        stream = await self.subscribe(peer)
        await self.attached()
        stream.subscribe(self.alpha, 7)
        self.assertTrue((await stream.event("transcript.live"))["reset"])
        before = list(self.wire.calls)
        for n in (10, 11):
            stream.ping(n)
            self.assertEqual(
                await stream.event("workbench.pong"),
                {"type": "workbench.pong", "sequence": n, "schemaVersion": 2},
            )
        self.assertEqual(self.wire.calls, before)
        await self.wire.q.put(
            json.dumps(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": T, "turnId": "t", "itemId": "i", "delta": "after-probe"},
                }
            )
        )
        patch_frame = await stream.event("transcript.live")
        self.assertEqual(patch_frame["subscription"], 7)
        self.assertFalse(patch_frame["reset"])
        self.assertIn("after-probe", json.dumps(patch_frame))
        self.app.state.repository.revoke(identity.user_id, identity.device_id)
        stream.ping(12)
        await asyncio.wait_for(stream.task, 3)
        frames = []
        while not stream.outgoing.empty():
            frames.append(stream.outgoing.get_nowait())
        self.assertEqual(frames[-1]["code"], 1008)
        self.assertFalse(any("workbench.pong" in m.get("text", "") for m in frames))

    async def test_returning_workbench_revalidates_only_still_loaded_threads(self):
        first = await self.subscribe(self.a)
        await self.attached()
        await first.close()
        await until(lambda: self.alpha.scan_task is None and self.beta.scan_task is None)
        # Simulate both freshness windows elapsing without touching the SSH transport.
        with patch("codex_rc.sessions.STALE_HINT_SECONDS", 0):
            for entry in (self.alpha, self.beta):
                entry.manager._scan_expiry.cancel()
                entry.manager._expire_snapshot()
        await until(lambda: not self.alpha.manager.states and not self.beta.manager.states)
        self.wires["beta"].unloaded.add(T)
        control = self.root + f"/threads/{T}/control"
        detached = (await self.a.get(control)).json()
        self.assertTrue(detached["attachmentPending"])
        self.assertFalse(detached["thread"]["attached"])
        self.assertEqual(detached["thread"]["status"], "notLoaded")
        self.assertIsNone(self.alpha.scan_task)
        manager = self.alpha.manager
        manager.scan_health.degraded = True
        self.assertFalse((await self.a.get(control)).json()["attachmentPending"])
        manager.scan_health.degraded = False
        release = asyncio.Event()
        request = self.alpha.rpc.request

        async def slow_attach(method, *args, **kwargs):
            if method == "thread/resume":
                await release.wait()
            return await request(method, *args, **kwargs)

        with patch.object(self.alpha.rpc, "request", slow_attach):
            second = await self.subscribe(self.a)
            await until(lambda: T in manager.verified and manager.states[T].buffer is not None)
            joining = (await self.a.get(control)).json()
            self.assertTrue(joining["attachmentPending"])
            self.assertEqual(joining["thread"]["status"], "idle")
            self.assertFalse(joining["thread"]["attached"])
            release.set()
            await until(lambda: manager.states[T].attached)
        await until(lambda: not self.beta.manager.scan_health.stale)
        self.assertFalse(self.beta.manager.states)
        self.assertEqual(sum(name == "thread/resume" for name, _ in self.wires["beta"].calls), 1)
        self.assertEqual(sum(name == "thread/resume" for name, _ in self.wire.calls), 2)
        ready = (await self.a.get(control)).json()
        self.assertTrue(ready["thread"]["attached"])
        self.assertFalse(ready["attachmentPending"])
        await second.close()

    async def test_fatal_exit_is_supervised_with_bounded_backoff_then_manual_scan(self):
        m = self.alpha.manager
        attempts = []
        scan = self.runtime.scan_loaded

        async def abort(entry, *args, **kwargs):
            if entry is self.beta:
                return await scan(entry, *args, **kwargs)
            attempts.append(time())
            raise RuntimeError("fixture-private-contents")

        with (
            patch.object(self.runtime, "scan_loaded", abort),
            patch("codex_rc.server.runtime.SCAN_BACKOFF", (0.05, 0.10)),
        ):
            await self.subscribe(self.a)
            await until(lambda: m.scan_health.degraded and self.alpha.scan_task is None)
            diag = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
            self.assertTrue(diag["stale"])
            self.assertTrue(diag["degraded"])
            self.assertIsNone(diag["nextRetryAt"])
            self.assertIsNone(diag["lastSuccessAt"])
            self.assertIsNotNone(diag["staleSince"])
            self.assertEqual(diag["errorCode"], "task_exited")
            self.assertNotIn("fixture-private", json.dumps(diag))
            self.assertEqual(diag["consecutiveFailures"], 3)
            counts = self.app.state.operational_counts()
            self.assertEqual(counts["onlineTargets"], 2)
            self.assertEqual(counts["degradedScans"], 1)
            self.assertEqual(counts["staleScans"], 1)
            m.scan_wakeup.set()
            await asyncio.sleep(0.20)
            self.assertEqual(len(attempts), 3)
        self.assertEqual((await self.a.post(self.root + "/scan")).status_code, 200)
        await until(lambda: self.alpha.scan_task is not None)
        await self.attached()
        self.assertFalse(m.scan_health.stale)
        self.assertFalse(m.scan_health.degraded)
        self.assertEqual(self.app.state.operational_counts()["degradedScans"], 0)

    async def test_timeout_and_rpc_error_are_distinct_from_ssh_loss(self):
        m = self.alpha.manager
        original = m.rpc.call
        attempts = []

        async def slow(name, params):
            if name == "thread/loaded/list":
                attempts.append(time())
                if len(attempts) == 1:
                    await asyncio.Event().wait()
                if len(attempts) == 2:
                    raise RpcError(-1, "fixture-private")
            return await original(name, params)

        with (
            patch.object(m.rpc, "call", slow),
            patch("codex_rc.sessions.SCAN_TIMEOUT", 0.15),
            patch("codex_rc.server.runtime.SCAN_BACKOFF", (0.12, 0.15)),
        ):
            await self.subscribe(self.a)
            await until(lambda: m.scan_health.failures == 1)
            first = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
            self.assertEqual(first["errorCode"], "timeout")
            self.assertTrue(first["stale"])
            self.assertGreater(first["nextRetryAt"], first["staleSince"])
            m.scan_wakeup.set()
            await until(lambda: m.scan_health.failures == 2)
            second = self.runtime.scan_diagnostics(self.identity, self.alpha.target)
            self.assertEqual(second["errorCode"], "rpc_error")
            self.assertEqual(second["staleSince"], first["staleSince"])
            self.assertEqual(second["epoch"], first["epoch"])
            self.assertGreaterEqual(attempts[1] - attempts[0], 0.25)
            await self.attached()
        self.assertEqual(len(attempts), 3)
        self.assertFalse(m.scan_health.stale)
        self.assertFalse(self.runtime.recovering)

    async def test_scan_lock_serializes_manual_refresh_and_rechecks_revocation_before_attach(self):
        peer = self.peer()
        peer_identity = self.app.state.auth.identity(peer.cookies[COOKIE])
        m = self.alpha.manager
        self.wire.pause_catalog = asyncio.Event()
        self.wire.calls.clear()
        stream = await self.subscribe(peer)
        await until(
            lambda: m.scan_lock.locked() and any(name == "thread/list" for name, _ in self.wire.calls)
        )
        manual = asyncio.create_task(peer.post(self.root + "/scan"))
        await until(lambda: self.app.state.read_budget.targets.get(self.alpha.target))
        self.assertEqual(sum(name == "thread/loaded/list" for name, _ in self.wire.calls), 1)
        self.app.state.repository.revoke(self.identity.user_id, peer_identity.device_id)
        self.wire.pause_catalog.set()
        self.assertEqual((await manual).status_code, 403)
        await stream.close()
        self.assertFalse(m.verified or m.states)
        self.assertTrue(self.alpha.online)
        self.assertIsNone(self.alpha.scan_task)
        self.assertIsNone(self.runtime.scan_diagnostics(peer_identity, self.alpha.target))
        self.assertFalse(any(name == "thread/resume" for name, _ in self.wire.calls))
        self.assertFalse(self.app.state.read_budget.targets)

    async def test_retry_and_recovery_reach_selected_websocket_without_polling(self):
        stream = await self.subscribe(self.a)
        await self.attached()
        stream.subscribe(self.alpha, 1)
        await stream.event("transcript.live")

        async def push(method, **params):
            await self.wire.q.put(json.dumps({"method": method, "params": {"threadId": T, **params}}))
            return await stream.event("transcript.live")

        await push("turn/started", turn={"id": "retry-turn", "status": "inProgress", "items": []})
        retry = await push(
            "error",
            turnId="retry-turn",
            willRetry=True,
            error={"message": "Reconnecting... 2/5", "additionalDetails": "private"},
        )
        self.assertEqual(retry["turns"][-1]["retryProgress"], "2/5")
        self.assertNotIn("private", json.dumps(retry))
        recovered = await push(
            "item/agentMessage/delta", turnId="retry-turn", itemId="answer", delta="resumed"
        )
        self.assertIsNone(recovered["turns"][-1]["retryProgress"])
        self.assertIn("resumed", json.dumps(recovered))

    async def test_stale_selection_is_reset_and_rechecked_before_stream_resumes(self):
        stream = await self.subscribe(self.a)
        await self.attached()
        stream.subscribe(self.alpha, 1, recovery=True)
        first = await stream.event("transcript.live")
        self.assertTrue(first["reset"])
        self.assertEqual(first["resetReason"], "initial")
        m = self.alpha.manager
        m.scan_failed("rpc_error")
        lost = await stream.event("transcript.live")
        self.assertTrue(lost["reset"])
        self.assertEqual(lost["resetReason"], "reattach")
        self.assertEqual(lost["turns"], [])
        self.assertNotIn("collaboration", lost)
        await self.wire.q.put(
            json.dumps(
                {
                    "method": "item/agentMessage/delta",
                    "params": {
                        "threadId": T,
                        "turnId": "turn",
                        "itemId": "reply",
                        "delta": "fixture-resumed",
                    },
                }
            )
        )
        await until(lambda: m.states[T].turns)
        await m.scan()
        resumed = await stream.event("transcript.live")
        self.assertTrue(resumed["reset"])
        self.assertEqual(resumed["resetReason"], "reattach")
        self.assertEqual(first["streamId"], resumed["streamId"])
        self.assertEqual([frame["seq"] for frame in (first, lost, resumed)], [1, 2, 3])
        self.assertIn("fixture-resumed", json.dumps(resumed))
        await self.runtime.stop(self.alpha.target)
        self.assertIsNone(self.alpha.scan_task)
        self.assertFalse(m.states or m.verified)
        self.assertIsNone(self.runtime.scan_diagnostics(self.identity, self.alpha.target))
        self.assertTrue(self.beta.online)

    async def test_transcript_recovery_opt_in_is_per_socket_and_per_selection(self):
        current = await self.subscribe(self.a)
        legacy = await self.subscribe(self.peer())
        await self.attached()
        legacy.subscribe(self.alpha, 1)
        current.subscribe(self.alpha, 1, recovery=True)
        old = await legacy.event("transcript.live")
        first = await current.event("transcript.live")
        self.assertEqual(first["turns"], old["turns"])
        self.assertNotIn("streamId", old)
        self.assertNotIn("seq", old)
        self.assertEqual(first["seq"], 1)
        self.assertNotIn("baseSeq", first)
        self.assertRegex(first["streamId"], "^[0-9a-f]{32}$")
        await self.wire.q.put(
            json.dumps(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": T, "turnId": "turn", "itemId": "reply", "delta": "live"},
                }
            )
        )
        patch = await current.event("transcript.live")
        self.assertEqual(patch["turns"], (await legacy.event("transcript.live"))["turns"])
        self.assertEqual(patch["streamId"], first["streamId"])
        self.assertEqual((patch["baseSeq"], patch["seq"]), (1, 2))
        self.assertNotIn("resetReason", patch)
        current.subscribe(self.alpha, 2, recovery=True)
        second = await current.event("transcript.live")
        self.assertNotEqual(second["streamId"], first["streamId"])
        self.assertEqual(second["seq"], 1)
        self.assertIn("live", json.dumps(second["turns"]))
        current.subscribe(self.alpha, 3)
        self.assertNotIn("streamId", await current.event("transcript.live"))

    async def test_reordered_selection_cannot_reactivate_previous_target(self):
        stream = await self.subscribe(self.a)
        await self.attached()
        for number, entry in ((1, self.alpha), (3, self.beta)):
            stream.subscribe(entry, number)
            frame = await stream.event("transcript.live")
            self.assertTrue(frame["reset"])
            self.assertEqual(frame["targetId"], entry.target)
        stream.subscribe(self.alpha, 2)
        for name in ("alpha", "beta"):
            await self.wires[name].q.put(
                json.dumps(
                    {
                        "method": "item/agentMessage/delta",
                        "params": {
                            "threadId": T,
                            "turnId": "turn",
                            "itemId": "reply",
                            "delta": "only-" + name,
                        },
                    }
                )
            )
        frame = await stream.event("transcript.live")
        self.assertEqual(frame["subscription"], 3)
        self.assertIn("only-beta", json.dumps(frame))
        self.assertNotIn("only-alpha", json.dumps(frame))
        await stream.close()
        fresh = await self.subscribe(self.a)
        fresh.subscribe(self.beta, 1)
        recovered = await fresh.event("transcript.live")
        self.assertTrue(recovered["reset"])
        self.assertIn("only-beta", json.dumps(recovered))
        self.assertNotIn("only-alpha", json.dumps(recovered))
        self.assertEqual(sum(method == "thread/resume" for method, _ in self.wires["beta"].calls), 1)
