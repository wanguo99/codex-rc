"""Central events integration regressions using an isolated synthetic App Server fixture."""

import asyncio
import json
from time import time
from unittest.mock import patch as mock_patch
from uuid import uuid4

import httpx

from codex_rc.central.web import COOKIE
from test_sessions import metadata, T


from central_catalog_fixture import CatalogFixture


class CatalogEventTests(CatalogFixture):
    def events_scope(self, client, *, origin=None, subprotocols=()):
        token = client.cookies.get(COOKIE)
        return {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "scheme": "wss",
            "path": "/api/v2/events",
            "raw_path": b"/api/v2/events",
            "query_string": b"",
            "root_path": "",
            "http_version": "1.1",
            "headers": [
                (b"host", b"localhost:6201"),
                (b"origin", (origin or self.origin).encode()),
                (b"cookie", f"{COOKIE}={token}".encode()),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("localhost", 6201),
            "subprotocols": list(subprotocols),
        }

    async def test_owner_feed_delivers_native_changes_to_each_listener(self):
        from codex_rc.central.events import OwnerEvents

        target = self.ids[0]
        manager = self.runtime.active[target].manager
        feed = OwnerEvents(self.runtime, self.identity)
        listeners = [asyncio.Event(), asyncio.Event()]
        feed.listeners.update(listeners)
        try:
            await asyncio.wait_for(feed.ready.wait(), 1)
            for event in listeners:
                event.clear()
            self.assertIn(feed.changed, manager.watchers)
            manager.catalog_changed()
            await asyncio.wait_for(asyncio.gather(*(event.wait() for event in listeners)), 1)
            self.assertEqual(feed.versions[target]["catalogRevision"], manager.catalog_revision)
        finally:
            feed.task.cancel()
            await asyncio.gather(feed.task, return_exceptions=True)
        self.assertNotIn(feed.changed, manager.watchers)

    async def test_scoped_interactions_are_manual_and_confirmed_by_native_event(self):
        alpha, beta = self.ids
        bases = [f"/api/v2/targets/{target}/threads/{T}" for target in self.ids]
        epochs = [self.runtime.active[target].manager.epoch for target in self.ids]
        for base, epoch in zip(bases, epochs):
            before = (await self.a.get(base + "/interactions")).json()
            self.assertFalse(before["attached"])
            self.assertEqual(before["pending"], [])
            self.assertEqual(
                (
                    await self.a.post(
                        base + "/resume", json={"connectionEpoch": epoch, "operationId": str(uuid4())}
                    )
                ).json()["state"],
                "confirmed",
            )

        # The pending index is complete only after checking the full loaded set.
        for target in self.ids:
            self.assertEqual((await self.a.post(f"/api/v2/targets/{target}/scan", json={})).status_code, 200)

        def request(req_id, method, params):
            return json.dumps({"id": req_id, "method": method, "params": {"threadId": T, **params}})

        for name in ("alpha", "beta"):
            await self.wires[name].q.put(
                request(
                    42,
                    "item/commandExecution/requestApproval",
                    {
                        **(
                            {"networkApprovalContext": {"host": "example.invalid", "protocol": "https"}}
                            if name == "alpha"
                            else {"command": "printf fixture", "cwd": "/fixture"}
                        ),
                        "availableDecisions": ["accept", "decline"],
                    },
                )
            )
        async with asyncio.timeout(2):
            while not all(self.runtime.active[t].manager.states[T].pending for t in self.ids):
                await asyncio.sleep(0.01)
        first, second = [(await self.a.get(base + "/interactions")).json() for base in bases]
        key, other_key = first["pending"][0]["key"], second["pending"][0]["key"]
        self.assertNotEqual(key, other_key)
        self.assertEqual(first["pending"][0]["title"], "网络访问审批")
        self.assertNotIn("contextIncomplete", first["pending"][0])
        self.assertEqual(first["pending"][0]["options"], ["accept", "decline"])
        self.assertEqual((await self.b.get(bases[0] + "/interactions")).status_code, 404)
        catalog = (await self.a.get("/api/v2/targets/" + alpha + "/threads")).json()
        self.assertTrue(catalog["threads"][0]["needsAttention"])
        self.assertEqual(catalog["threads"][0]["pendingKeys"], [key])
        # An unrelated search cannot hide requests from the independent index.
        for target, expected_key, epoch in zip(self.ids, (key, other_key), epochs):
            base = "/api/v2/targets/" + target
            response = await self.a.get(base + "/pending")
            self.assertEqual(response.status_code, 200)
            index = response.json()
            self.assertTrue(index["complete"])
            self.assertEqual(index["targetId"], target)
            self.assertEqual(index["epoch"], epoch)
            self.assertEqual(index["items"][0]["threadId"], T)
            self.assertEqual(index["items"][0]["pendingKeys"], [expected_key])
            self.assertNotIn("command", index["items"][0])
            self.assertEqual((await self.b.get(base + "/pending")).status_code, 404)
        url = bases[0] + "/interactions/" + key + "/responses"
        self.assertRegex(first["pending"][0]["contextVersion"], r"^[a-f0-9]{64}$")
        body = {
            "connectionEpoch": epochs[0],
            "operationId": str(uuid4()),
            "choice": "decline",
            "contextVersion": first["pending"][0]["contextVersion"],
        }
        self.assertEqual((await self.b.post(url, json=body)).status_code, 404)
        self.assertEqual(
            (await self.a.post(url, json={**body, "connectionEpoch": epochs[1]})).status_code, 409
        )
        wrong = await self.a.post(
            bases[1] + "/interactions/" + key + "/responses",
            json={**body, "connectionEpoch": epochs[1], "operationId": str(uuid4())},
        )
        self.assertEqual(wrong.json()["state"], "rejected")
        self.assertFalse(self.wires["alpha"].responses or self.wires["beta"].responses)
        result = (await self.a.post(url, json=body)).json()
        self.assertEqual(result["state"], "awaiting_confirmation")
        # The retired direct-target suite also exercised two devices. Preserve
        # this invariant against the actual shared SSH-target runtime.
        token = "second-approval-fixture-device"
        self.app.state.repository.issue(
            self.identity.user_id, "hash", self.app.state.auth.digest(token), time() + 600
        )
        async with httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
            cookies={COOKIE: token},
        ) as other_device:
            self.assertEqual(
                (await other_device.get(bases[0] + "/interactions")).json()["pending"][0]["key"], key
            )
            replies = await asyncio.gather(self.a.post(url, json=body), other_device.post(url, json=body))
            self.assertTrue(all(reply.status_code == 200 and reply.json() == result for reply in replies))
        self.assertEqual(self.wires["alpha"].responses, [{"id": 42, "result": {"decision": "decline"}}])
        self.assertFalse(self.wires["beta"].responses)
        self.assertEqual((await self.a.post(url, json={**body, "choice": "accept"})).status_code, 409)
        pending = (await self.a.get(bases[0] + "/interactions")).json()["pending"]
        self.assertTrue(pending[0]["submitted"])
        resolve = json.dumps({"method": "serverRequest/resolved", "params": {"threadId": T, "requestId": 42}})
        await self.wires["beta"].q.put(resolve)
        await asyncio.sleep(0)
        record_url = f"/api/v2/targets/{alpha}/operations/{body['operationId']}"
        self.assertEqual((await self.a.get(record_url)).json()["state"], "awaiting_confirmation")
        await self.wires["alpha"].q.put(resolve)
        async with asyncio.timeout(2):
            while (await self.a.get(record_url)).json()["state"] != "confirmed":
                await asyncio.sleep(0.01)
        self.assertEqual((await self.a.get(bases[0] + "/interactions")).json()["pending"], [])
        expired = await self.a.post(url, json={**body, "operationId": str(uuid4())})
        self.assertEqual(expired.json()["state"], "rejected")
        self.assertEqual(len(self.wires["alpha"].responses), 1)
        # Native question answers are explicit and validated by the same domain adapter.
        await self.wires["alpha"].q.put(
            request(
                43,
                "item/tool/requestUserInput",
                {
                    "questions": [
                        {
                            "id": "q",
                            "header": "Fixture",
                            "question": "Choose",
                            "options": [{"label": "A", "description": "A"}],
                        }
                    ],
                },
            )
        )
        async with asyncio.timeout(2):
            while not self.runtime.active[alpha].manager.states[T].pending:
                await asyncio.sleep(0.01)
        question = (await self.a.get(bases[0] + "/interactions")).json()["pending"][0]
        answer_url = bases[0] + "/interactions/" + question["key"] + "/responses"
        answer_body = {
            "contextVersion": question["contextVersion"],
            "connectionEpoch": epochs[0],
            "operationId": str(uuid4()),
            "answers": {"q": ["A"]},
        }
        result = (await self.a.post(answer_url, json=answer_body)).json()
        self.assertEqual(result["state"], "awaiting_confirmation")
        self.assertEqual(self.wires["alpha"].responses[-1]["result"], {"answers": {"q": {"answers": ["A"]}}})
        await self.runtime.stop(alpha)
        record_url = f"/api/v2/targets/{alpha}/operations/{answer_body['operationId']}"
        self.assertEqual((await self.a.get(record_url)).json()["state"], "unknown")

    async def test_central_push_muted_target_and_device_revocation_no_network(self):
        from base64 import urlsafe_b64encode
        from unittest.mock import patch
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from codex_rc.central.notifications import Notice

        push = self.app.state.push
        alpha, beta = self.ids
        public = (
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        )
        encode = lambda b: urlsafe_b64encode(b).decode().rstrip("=")
        body = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/synthetic-fixture",
            "keys": {"p256dh": encode(public), "auth": encode(b"a" * 16)},
            "mutedThreads": [{"targetId": alpha, "threadId": T}],
        }
        self.assertEqual((await self.a.get("/api/v2/push")).json()["available"], True)
        self.assertEqual(
            (
                await self.a.post(
                    "/api/v2/push", json={**body, "endpoint": "https://example.invalid/synthetic"}
                )
            ).status_code,
            422,
        )
        saved = (await self.a.post("/api/v2/push", json=body)).json()
        self.assertEqual(saved["mutedThreads"], body["mutedThreads"])
        from codex_rc.central.notifications import CentralPush

        with self.runtime.registry.repo.db() as db:
            encrypted = db.execute("SELECT data FROM central_push_subscriptions").fetchone()[0]
            self.assertNotIn(body["endpoint"], encrypted)
            self.assertNotIn(body["keys"]["auth"], encrypted)
            self.assertNotIn(
                b"PRIVATE KEY", db.execute("SELECT ciphertext FROM central_push_key").fetchone()[0]
            )
        self.assertEqual(
            CentralPush(self.runtime, b"d" * 32, "mailto:fixture@example.invalid").public_key, push.public_key
        )

        self.assertEqual(
            (await self.b.post("/api/v2/push", json={**body, "mutedThreads": []})).status_code, 409
        )
        peer_body = {**body, "endpoint": body["endpoint"] + "-other", "mutedThreads": []}
        self.assertEqual((await self.b.post("/api/v2/push", json=peer_body)).status_code, 200)
        scopes = await push.scopes(self.identity)
        with patch("codex_rc.central.notifications.send_web_push", return_value=None) as send:
            await push.deliver(
                Notice(self.identity, alpha, scopes[alpha][1], scopes[alpha][2], "attention", T)
            )
            send.assert_not_called()
            await push.deliver(Notice(self.identity, beta, scopes[beta][1], scopes[beta][2], "attention", T))
            self.assertEqual(send.call_count, 1)
            self.assertEqual(send.call_args.args[-2].endpoint, body["endpoint"])
            self.assertEqual(send.call_args.args[-1], {"kind": "attention", "targetId": beta, "threadId": T})
            self.runtime.registry.repo.revoke(self.identity.user_id, self.identity.device_id)
            await push.deliver(Notice(self.identity, beta, scopes[beta][1], scopes[beta][2], "attention", T))
            self.assertEqual(send.call_count, 1)
        with self.runtime.registry.repo.db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM central_push_subscriptions WHERE user_id=?",
                    (self.identity.user_id,),
                ).fetchone()[0],
                0,
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_push_subscriptions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_push_mutes").fetchone()[0], 0)

    async def test_ws_selected_transcript_sends_native_delta_before_completion(self):
        from codex_rc.domain import ThreadState

        manager = self.runtime.active[self.ids[0]].manager
        state = manager.states[T] = ThreadState(T, metadata(T, {"type": "active"}), attached=True)
        manager.verified.add(T)
        state.absorb_turn({"id": "live-turn", "status": "inProgress", "items": []})
        selection = {"target": self.ids[0], "epoch": manager.epoch, "threadId": T}

        def delta(text):
            manager.event(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": T, "turnId": "live-turn", "itemId": "live-reply", "delta": text},
                },
                manager.last_seq + 1,
            )

        def command_delta(text):
            manager.event(
                {
                    "method": "item/commandExecution/outputDelta",
                    "params": {"threadId": T, "turnId": "live-turn", "itemId": "command", "delta": text},
                },
                manager.last_seq + 1,
            )

        delta("first line")
        manager.event(
            {
                "method": "item/started",
                "params": {
                    "threadId": T,
                    "turnId": "live-turn",
                    "item": {
                        "id": "command",
                        "type": "commandExecution",
                        "status": "inProgress",
                        "command": "fixture read",
                        "commandActions": [{"type": "read", "name": "fixture.txt"}],
                    },
                },
            },
            manager.last_seq + 1,
        )
        command_delta("first command output")
        # The app and all native connection tasks run on the same event loop.
        # No real network, credentials or shared daemon are used.
        for web, allowed in ((self.b, False), (self.a, True)):
            token = web.cookies.get(COOKIE)
            device = self.app.state.auth.identity(token).device_id
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            await incoming.put({"type": "websocket.connect"})
            scope = self.events_scope(web, subprotocols=["codex-rc-v2", "device." + device])
            pause_catalog_send = False
            continue_catalog_send = asyncio.Event()

            async def send(message):
                await outgoing.put(message)
                if (
                    pause_catalog_send
                    and message["type"] == "websocket.send"
                    and json.loads(message["text"])["type"] == "targets.changed"
                ):
                    await continue_catalog_send.wait()

            task = asyncio.create_task(self.app(scope, incoming.get, send))
            try:

                async def next_event(kind):
                    async with asyncio.timeout(5):
                        while True:
                            message = await outgoing.get()
                            self.assertNotEqual(message["type"], "websocket.close")
                            if message["type"] == "websocket.send":
                                event = json.loads(message["text"])
                                if event["type"] == kind:
                                    return event

                self.assertEqual((await asyncio.wait_for(outgoing.get(), 3))["type"], "websocket.accept")
                await next_event("targets.changed")

                async def subscribe(number, **options):
                    await incoming.put(
                        {
                            "type": "websocket.receive",
                            "text": json.dumps(
                                {
                                    "type": "transcript.subscribe",
                                    "subscription": number,
                                    "scope": selection,
                                    **options,
                                }
                            ),
                        }
                    )
                    return await next_event("transcript.live")

                snapshot = await subscribe(7)
                self.assertTrue(snapshot["reset"])
                self.assertNotIn("activity", snapshot)
                if not allowed:
                    self.assertEqual(snapshot["turns"], [])
                    forbidden = await subscribe(8, activity=True)
                    self.assertIsNone(forbidden["activity"])
                    continue
                self.assertEqual(snapshot["turns"][-1]["items"][-1]["text"], "first line")
                # Force recent confirmation between this stream's metadata and transcript checks.
                pause_catalog_send = True
                manager.catalog_changed()
                await next_event("targets.changed")
                with mock_patch("codex_rc.central.auth.verify_password", return_value=True):
                    confirmation = await web.post("/api/v2/auth/confirm", json={"password": "fixture"})
                self.assertEqual(confirmation.status_code, 200)
                delta("\nsecond line")
                pause_catalog_send = False
                continue_catalog_send.set()
                patch = await next_event("transcript.live")
                self.assertFalse(patch["reset"])
                self.assertEqual(patch["turns"][-1]["items"][-1]["delta"], "\nsecond line")
                self.assertNotIn("text", patch["turns"][-1]["items"][-1])
                self.assertEqual(patch["subscription"], 7)
                enabled = await subscribe(8, activity=True)
                self.assertEqual(enabled["activity"]["turnId"], "live-turn")
                self.assertEqual(enabled["activity"]["items"][0]["output"], "first command output")
                self.assertEqual(
                    enabled["activity"]["items"][0]["activityActions"],
                    [{"type": "read", "text": "fixture.txt"}],
                )
                control_revision = manager.last_control_seq
                command_delta("\nnext command output")
                command_patch = await next_event("transcript.live")
                self.assertEqual(command_patch["turns"], [])
                self.assertEqual(
                    command_patch["activity"]["items"][0]["output"],
                    "first command output\nnext command output",
                )
                self.assertEqual(manager.last_control_seq, control_revision)
                disabled = await subscribe(9)
                self.assertNotIn("activity", disabled)
                self.app.state.repository.revoke(self.identity.user_id, device)
                delta("\nwithheld")
                closed = await asyncio.wait_for(outgoing.get(), 5)
                self.assertEqual((closed["type"], closed["code"]), ("websocket.close", 1008))
            finally:
                continue_catalog_send.set()
                await incoming.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(task, 5)

    async def test_ws_origin_and_owner_isolation(self):
        async def first_frame(web, **options):
            incoming, outgoing = asyncio.Queue(), asyncio.Queue()
            await incoming.put({"type": "websocket.connect"})
            # The shared owner feed uses managers attached to this fixture's
            # asyncio loop. TestClient would create a different loop per socket.
            task = asyncio.create_task(
                self.app(self.events_scope(web, **options), incoming.get, outgoing.put)
            )
            try:
                async with asyncio.timeout(5):
                    frame = await outgoing.get()
                    if frame["type"] == "websocket.close":
                        return frame
                    self.assertEqual(frame["type"], "websocket.accept")
                    message = await outgoing.get()
                    self.assertEqual(message["type"], "websocket.send")
                    return json.loads(message["text"])
            finally:
                await incoming.put({"type": "websocket.disconnect", "code": 1000})
                await asyncio.wait_for(task, 5)

        rejected_origin = await first_frame(self.b, origin="https://elsewhere.invalid")
        self.assertEqual((rejected_origin["type"], rejected_origin["code"]), ("websocket.close", 1008))
        self.assertEqual(await first_frame(self.b), {"type": "targets.changed", "targets": {}})
        rejected_device = await first_frame(self.b, subprotocols=["codex-rc-v2", "device.foreign"])
        self.assertEqual((rejected_device["type"], rejected_device["code"]), ("websocket.close", 1008))
        owner = await first_frame(self.a)
        self.assertEqual(owner["type"], "targets.changed")
        self.assertEqual(set(owner["targets"]), set(self.ids))
