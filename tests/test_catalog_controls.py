"""Codex RC control integration regressions using an isolated synthetic App Server fixture."""

import json
from uuid import uuid4

import httpx
from browser_client import AsyncBrowserClient

from test_sessions import T


from catalog_fixture import CatalogFixture


class CatalogControlTests(CatalogFixture):
    async def test_native_failure_is_visible_and_does_not_require_quota_or_resume(self):
        from codex_rc.server.live_transcript import live_projection

        target = self.ids[0]
        entry = self.runtime.active[target]
        wire = self.wires["alpha"]
        base = f"/api/v2/targets/{target}/threads/{T}"

        def op(**values):
            return {"connectionEpoch": entry.manager.epoch, "operationId": str(uuid4()), **values}

        await self.a.post(base + "/resume", json=op())
        state = entry.manager.require(T)
        state.metadata["status"] = {"type": "systemError"}
        wire.calls.clear()
        guidance = "Native guidance " * 26 + "via https://openai.com/example. Continue.\nNext step."
        for error, expected in [
            ({"message": guidance}, guidance),
            (
                {"message": "Read https://help.openai.com/example?token=private then retry."},
                "Read https://help.openai.com/example then retry.",
            ),
            ({"message": "Retry https://private.invalid/auth and continue."}, "and continue."),
            ({"message": "Service unavailable\nX-Trace: private\nprivate"}, "Service unavailable"),
            ({"message": "说明" * 2400}, "说…"),
            (
                {
                    "message": "unexpected status 403 Forbidden: <html>private</html>, url: https://example.invalid/?token=private",
                    "codexErrorInfo": {"httpConnectionFailed": {"httpStatusCode": 403}},
                },
                "403 Forbidden",
            ),
            (
                {"message": "provider temporarily unavailable", "codexErrorInfo": "other"},
                "provider temporarily unavailable",
            ),
            ({"message": "Authorization: Bearer private"}, "失败"),
            (None, "失败"),
        ]:
            failed = {"id": "turn", "status": "failed", "error": error}
            state.hydrate({"data": [failed]})
            wire.failed_turn = failed
            self.assertIsNone((await self.a.get(base + "/control")).json()["quotaRecovery"])
            history = (await self.a.get(base + "/transcript")).json()
            live = live_projection(state)
            for turn in (history["turns"][0], live[0]):
                self.assertIn(expected, turn["failureMessage"])
                self.assertNotIn("private", str(turn))
        self.assertFalse(
            any(m in ("account/rateLimits/read", "thread/resume", "turn/start") for m, _ in wire.calls)
        )
        state.pending_uncertain = True
        rejected = await self.a.post(base + "/messages", json=op(text="blocked", expectedTurnId=None))
        self.assertEqual(rejected.json()["state"], "rejected")
        state.pending_uncertain = False
        wire.failed_turn = dict(failed, id="changed")
        stale = await self.a.post(base + "/messages", json=op(text="stale", expectedTurnId=None))
        self.assertEqual(stale.json()["state"], "rejected")
        wire.failed_turn = failed
        body = op(text="manual next", expectedTurnId=None)
        for _ in range(2):
            result = await self.a.post(base + "/messages", json=body)
            self.assertEqual(result.json()["state"], "confirmed", result.text)
        writes = [params for m, params in wire.calls if m.startswith("turn/")]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0]["input"], [{"type": "text", "text": "manual next"}])

    async def test_quota_recovery_requires_latest_failure_and_explicit_new_message(self):
        target = self.ids[0]
        entry = self.runtime.active[target]
        wire = self.wires["alpha"]
        base = f"/api/v2/targets/{target}/threads/{T}"

        def op(**values):
            return {"connectionEpoch": entry.manager.epoch, "operationId": str(uuid4()), **values}

        async def recovery():
            return (await self.a.get(base + "/control")).json()["quotaRecovery"]

        await self.a.post(base + "/resume", json=op())
        state = entry.manager.require(T)
        state.metadata["status"] = {"type": "systemError"}
        failed = {"id": "failed", "status": "failed", "error": {"codexErrorInfo": "other"}}
        wire.failed_turn = failed
        state.hydrate({"data": [failed]})
        self.assertIsNone(await recovery())
        failed["error"]["codexErrorInfo"] = "usageLimitExceeded"
        state.hydrate({"data": [failed]})
        wire.used_percent = 100
        self.assertEqual(await recovery(), "waiting")
        wire.used_percent = 0
        entry.usage.cache.pop("limits")
        self.assertEqual(await recovery(), "ready")
        state.pending_uncertain = True
        self.assertIsNone(await recovery())
        state.pending_uncertain = False
        wire.used_percent = 100
        entry.usage.cache.pop("limits")
        self.assertEqual(await recovery(), "waiting")
        wire.failed_turn = dict(failed, id="changed")
        rejected = await self.a.post(base + "/messages", json=op(text="stale", expectedTurnId=None))
        self.assertEqual(rejected.json()["state"], "rejected")
        self.assertFalse(any(m.startswith("turn/") for m, _ in wire.calls))
        wire.failed_turn = failed
        body = op(text="next", expectedTurnId=None)
        for _ in range(2):
            result = await self.a.post(base + "/messages", json=body)
            self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual([m for m, _ in wire.calls if m.startswith("turn/")], ["turn/start"])
        self.assertIsNone(await recovery())

    async def test_history_image_is_lazy_authorized_and_bounded(self):
        from base64 import b64encode, b64decode
        from io import BytesIO
        from PIL import Image

        base = f"/api/v2/targets/{self.ids[0]}/threads/{T}"
        wire = self.wires["alpha"]
        stream = BytesIO()
        Image.new("RGB", (1600, 800), "white").save(stream, format="PNG")
        wire.history_item = {
            "id": "photo",
            "type": "userMessage",
            "content": [
                {"type": "text", "text": "literal\n[image]"},
                {"type": "image", "url": "data:image/png;base64," + b64encode(stream.getvalue()).decode()},
                {"type": "image", "url": "https://invalid.example/private"},
                {"type": "image", "url": "data:image/png;base64,AAAA"},
                {"type": "localImage", "path": "private"},
            ],
        }
        page = await self.a.get(base + "/transcript")
        self.assertEqual(page.json()["turns"][0]["items"][0]["imageLines"], [2, 3, 4])
        self.assertNotIn("base64", page.text)
        self.assertNotIn("private", page.text)
        url = base + "/items/photo?turnId=turn&images=true"
        self.assertEqual((await self.b.get(url)).status_code, 404)
        self.assertEqual((await self.a.get(url.replace("turnId=turn", "turnId=incorrect"))).status_code, 404)
        images = (await self.a.get(url)).json()["images"]
        self.assertEqual(images[1:], [None, None])
        self.assertTrue(images[0].startswith("data:image/jpeg;base64,"))
        with Image.open(BytesIO(b64decode(images[0].split(",")[1]))) as preview:
            self.assertEqual(preview.size, (1024, 512))
        self.assertFalse(any(m == "thread/resume" for m, _ in wire.calls))

    async def test_image_only_start_and_steer_omit_empty_text(self):
        from base64 import b64encode
        from io import BytesIO
        from PIL import Image

        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        epoch = self.runtime.active[target].manager.epoch

        def operation():
            return dict(connectionEpoch=epoch, operationId=str(uuid4()))

        await self.a.post(base + "/resume", json=operation())
        for extra in ({}, {"files": [{"name": "x", "content": "a"}]}):
            response = await self.a.post(
                base + "/messages", json=dict(**operation(), text="  ", expectedTurnId=None, **extra)
            )
            self.assertEqual(response.status_code, 422)
        stream = BytesIO()
        Image.new("RGB", (2, 2), "white").save(stream, format="PNG")
        image = "data:image/png;base64," + b64encode(stream.getvalue()).decode()
        for expected, text in ((None, ""), ("fixture-turn", "  ")):
            response = await self.a.post(
                base + "/messages",
                json=dict(**operation(), text=text, expectedTurnId=expected, images=[image]),
            )
            self.assertEqual(response.json()["state"], "confirmed", response.text)
        calls = [
            (method, [part["type"] for part in params["input"]])
            for method, params in self.wires["alpha"].calls
            if method in ("turn/start", "turn/steer")
        ]
        self.assertEqual(calls, [("turn/start", ["image"]), ("turn/steer", ["image"])])

    async def test_message_limits_match_deployment_and_accept_larger_payloads(self):
        limits = (await self.a.get("/api/v2/deployment")).json()["messageLimits"]
        self.assertEqual(
            limits,
            dict(
                messageChars=64000,
                imageCount=10,
                imageSourceBytes=20_000_000,
                fileCount=10,
                textFileBytes=1048576,
                projectFileBytes=1073741824,
            ),
        )
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        body = dict(connectionEpoch=self.runtime.active[target].manager.epoch, operationId=str(uuid4()))
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        text = "文" * 64000
        small = dict(name="f", content="a")
        files = [small] * 9 + [dict(name="g", content="a" * (1048576 - 19))]
        payload = dict(**body, text=text, expectedTurnId=None, files=files)
        payload["operationId"] = str(uuid4())
        for invalid in [
            dict(files=[small] * 11),
            dict(images=["bad"] * 11),
            dict(text=text + "a"),
            dict(files=files[:-1] + [dict(name="gg", content=files[-1]["content"])]),
        ]:
            response = await self.a.post(base + "/messages", json=payload | invalid)
            self.assertEqual(response.status_code, 422)
        response = await self.a.post(base + "/messages", json=payload)
        self.assertEqual(response.json()["state"], "confirmed")
        inputs = next(p["input"] for m, p in self.wires["alpha"].calls if m == "turn/start")
        self.assertEqual(len(inputs), 11)
        self.assertEqual(inputs[0]["text"], text)

    async def test_text_file_attachments_preserve_scope_and_operation_replay(self):
        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"
        body = {"connectionEpoch": epoch, "operationId": str(uuid4())}
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json()["state"], "confirmed")
        file = {"name": "sample.csv", "content": "item,count\nfixture,7\n"}
        message = {
            **body,
            "operationId": str(uuid4()),
            "text": "synthetic attachment fixture",
            "expectedTurnId": None,
            "files": [file],
        }
        self.assertEqual((await self.b.post(base + "/messages", json=message)).status_code, 404)
        wire = self.wires["alpha"]
        for invalid in (
            {**file, "name": "../escape.txt"},
            {**file, "content": "binary\x00text"},
            {**file, "content": "测" * 350_000},
        ):
            response = await self.a.post(base + "/messages", json={**message, "files": [invalid]})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertFalse(any(method == "turn/start" for method, _ in wire.calls))
        result = await self.a.post(base + "/messages", json=message)
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual((await self.a.post(base + "/messages", json=message)).json(), result.json())
        changed = {**message, "files": [{**file, "content": "changed"}]}
        self.assertEqual((await self.a.post(base + "/messages", json=changed)).status_code, 409)
        [request] = [params for method, params in wire.calls if method == "turn/start"]
        self.assertEqual(
            request["input"],
            [
                {"type": "text", "text": message["text"]},
                {"type": "text", "text": f"文件附件 {file['name']}\n{file['content']}"},
            ],
        )
        self.assertNotIn(file["content"].encode(), self.runtime.registry.repo.path.read_bytes())

    async def test_explicit_control_scoped_resume_message_and_interrupt(self):
        target = self.ids[0]
        epoch = self.runtime.active[target].manager.epoch
        base = f"/api/v2/targets/{target}/threads/{T}"

        def op(**values):
            return {"connectionEpoch": epoch, "operationId": str(uuid4()), **values}

        catalog = (await self.a.get(f"/api/v2/targets/{target}/threads")).json()
        self.assertIn(T, catalog["loadedIds"])
        preview = (await self.a.get(base + "/control")).json()["thread"]
        self.assertFalse(preview["attached"])
        profiles = await self.a.get(base + "/permission-profiles")
        self.assertEqual(profiles.status_code, 409)
        self.assertEqual(profiles.json()["detail"], "请先接入此会话。")
        self.assertFalse(any(method == "thread/resume" for method, _ in self.wires["alpha"].calls))
        body = op()
        self.assertEqual((await self.b.post(base + "/resume", json=body)).status_code, 404)
        outdated = await self.a.post(base + "/resume", json={**body, "connectionEpoch": "stale"})
        self.assertEqual(outdated.status_code, 409)
        self.assertEqual(outdated.json()["code"], "STALE_SCOPE")
        self.assertTrue(outdated.json()["requestId"])
        response = await self.a.post(base + "/resume", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.assertEqual((await self.a.post(base + "/resume", json=body)).json(), response.json())
        self.assertEqual(sum(method == "thread/resume" for method, _ in self.wires["alpha"].calls), 1)
        control = (await self.a.get(base + "/control")).json()
        self.assertTrue(control["thread"]["attached"])
        self.assertTrue(control["thread"]["canSend"])
        text = "synthetic manual fixture"
        message = op(text=text, expectedTurnId=None)
        result = await self.a.post(base + "/messages", json=message)
        self.assertEqual(result.json()["state"], "confirmed", result.text)
        self.assertEqual((await self.a.post(base + "/messages", json=message)).json(), result.json())
        self.assertEqual(
            (await self.a.post(base + "/messages", json={**message, "text": "different"})).status_code, 409
        )
        stale = await self.a.post(base + "/messages", json=op(text="fixture", expectedTurnId="stale-turn"))
        self.assertEqual(stale.json()["state"], "rejected")
        steered = await self.a.post(
            base + "/messages", json=op(text="fixture follow-up", expectedTurnId="fixture-turn")
        )
        self.assertEqual(steered.json()["state"], "confirmed", steered.text)
        stopped = await self.a.post(base + "/interrupt", json=op(expectedTurnId="fixture-turn"))
        self.assertEqual(stopped.json()["state"], "confirmed", stopped.text)
        self.assertEqual(
            [m for m, _ in self.wires["alpha"].calls if m.startswith("turn/")],
            ["turn/start", "turn/steer", "turn/interrupt"],
        )
        self.assertFalse(
            any(m.startswith("turn/") or m == "thread/resume" for m, _ in self.wires["beta"].calls)
        )
        self.assertNotIn(text.encode(), self.runtime.registry.repo.path.read_bytes())

    async def test_target_settings_details_and_image_inputs_without_queue(self):
        from base64 import b64encode
        from io import BytesIO
        from PIL import Image

        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch

        def op(**extra):
            return {"operationId": str(uuid4()), "connectionEpoch": epoch, **extra}

        # The expanded body budget is restricted to authenticated message uploads.
        large = op(text="fixture", expectedTurnId=None, images=["data:image/png;base64," + "A" * 150000])
        async with AsyncBrowserClient(
            base_url=self.origin, transport=httpx.ASGITransport(app=self.app), headers={"origin": self.origin}
        ) as anonymous:
            self.assertEqual((await anonymous.post(base + "/messages", json=large)).status_code, 401)
            self.assertEqual((await anonymous.patch(base + "/settings", json=large)).status_code, 413)
        self.assertEqual((await self.a.get(base + "/queue")).status_code, 404)
        self.assertEqual((await self.a.post(base + "/resume", json=op())).json()["state"], "confirmed")
        profiles = (await self.a.get(base + "/permission-profiles")).json()
        self.assertEqual([p["allowed"] for p in profiles["items"]], [True, False])
        self.assertEqual(
            (await self.b.patch(base + "/settings", json=op(permissions="fixture-safe"))).status_code, 404
        )
        self.assertEqual(
            (await self.a.patch(base + "/settings", json=op(permissions="fixture-denied"))).json()["state"],
            "rejected",
        )
        self.assertEqual(
            (
                await self.a.patch(base + "/settings", json=op(permissions="fixture-safe", model="fixture"))
            ).status_code,
            422,
        )
        changed = (await self.a.patch(base + "/settings", json=op(permissions="fixture-safe"))).json()
        self.assertEqual(changed["state"], "confirmed")
        self.assertEqual(wire.profile, "fixture-safe")
        self.assertEqual(
            (await self.a.get(base + "/control")).json()["thread"]["permissionProfile"], "fixture-safe"
        )
        self.assertEqual(
            (
                await self.a.patch(
                    base + "/settings", json=op(model="fixture", effort="medium", serviceTier="priority")
                )
            ).json()["state"],
            "confirmed",
        )
        details = (await self.a.get(base + "/details")).json()
        self.assertEqual(details["goal"]["goal"]["objective"], "fixture goal")
        self.assertEqual(details["children"]["items"], [])
        self.assertEqual((await self.a.get(base + "/queue")).status_code, 404)
        self.assertEqual((await self.a.post(base + "/queue", json=op(text="fixture"))).status_code, 404)
        self.assertEqual(len(wire.queue_items), 1)
        self.assertFalse(any(m.startswith("thread/queue/") for m, _ in wire.calls))
        bad = (
            await self.a.post(
                base + "/messages",
                json=op(text="fixture", expectedTurnId=None, images=["https://example.invalid/image.png"]),
            )
        ).json()
        self.assertEqual(bad["state"], "rejected")
        self.assertFalse(any(m == "turn/start" for m, _ in wire.calls))
        stream = BytesIO()
        Image.new("RGB", (2, 2), "white").save(stream, format="PNG")
        image = "data:image/png;base64," + b64encode(stream.getvalue()).decode()
        sent = (
            await self.a.post(
                base + "/messages", json=op(text="fixture image", expectedTurnId=None, images=[image] * 10)
            )
        ).json()
        self.assertEqual(sent["state"], "confirmed")
        inputs = next(p["input"] for m, p in wire.calls if m == "turn/start")
        self.assertEqual(inputs[0], {"type": "text", "text": "fixture image"})
        self.assertEqual(len(inputs), 11)
        self.assertTrue(inputs[1]["url"].startswith("data:image/jpeg;base64,"))
        self.assertFalse(
            any(
                m.startswith("thread/queue/") or m == "thread/settings/update" or m == "turn/start"
                for m, _ in self.wires["beta"].calls
            )
        )

    async def test_first_identity_loads_preferences_but_an_account_change_retires_the_epoch(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        view = base + "/preferences"
        wire = self.wires["alpha"]
        entry = self.runtime.active[target]
        epoch = entry.manager.epoch
        wire.account_type = None
        initial = (await self.a.get(view)).json()
        self.assertFalse(initial["writable"])
        self.assertIsNone(initial["scope"])
        wire.account_type = "chatgpt"
        entry.usage.cache.clear()
        current = (await self.a.get(view)).json()
        self.assertTrue(current["writable"])
        self.assertTrue(current["scope"])
        self.assertEqual(current["epoch"], epoch)
        self.assertEqual(current["revision"], 0)
        self.assertEqual(current["data"], {"pins": [], "manualOrder": [], "seen": {}})
        wire.account_id = "other-account"
        entry.usage.cache.clear()
        changed = await self.a.get(view)
        self.assertEqual(changed.status_code, 409, changed.text)
        self.assertNotIn("data", changed.json())
        self.assertNotEqual(entry.manager.epoch, epoch)
        self.assertFalse(entry.manager.connected)
        with self.runtime.registry.repo.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM central_preferences").fetchone())

    async def test_preferences_cas_target_account_and_revocation(self):
        alpha, beta = self.ids
        paths = [f"/api/v2/targets/{target}/preferences" for target in self.ids]
        a, b = [(await self.a.get(path)).json() for path in paths]
        self.assertTrue(a["writable"])
        self.assertNotEqual(a["scope"], b["scope"])
        body = {
            "connectionEpoch": a["epoch"],
            "scope": a["scope"],
            "revision": 0,
            "data": {
                "pins": [T],
                "manualOrder": [T],
                "seen": {T: "a" * 24},
            },
        }
        retired = {
            "hidden": ["not-in-account"],
            "tags": [{"id": "project", "label": "Fixture", "color": "blue"}],
            "tagAssignments": {"not-in-account": ["project"]},
        }
        self.assertEqual((await self.b.patch(paths[0], json=body)).status_code, 404)
        legacy_request = {**body, "data": {**body["data"], **retired}}
        self.assertEqual((await self.a.patch(paths[0], json=legacy_request)).status_code, 422)
        saved = (await self.a.patch(paths[0], json=body)).json()
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(saved["data"], body["data"])
        with self.runtime.registry.repo.db(write=True) as db:
            db.execute(
                "UPDATE central_preferences SET data=? WHERE target_id=?",
                (json.dumps({**body["data"], **retired}), alpha),
            )
        entry = self.runtime.active[alpha]
        self.wires["alpha"].has_workspace_routing = False
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(paths[0])).json(), saved)
        self.assertEqual((await self.a.get(paths[1])).json()["data"]["pins"], [])
        self.assertEqual((await self.a.patch(paths[0], json=body)).status_code, 409)
        self.assertEqual(
            (await self.a.patch(paths[1], json={**body, "connectionEpoch": b["epoch"]})).status_code, 409
        )
        invalid = {**body, "revision": 1, "data": {"pins": ["not-in-account"]}}
        self.assertEqual((await self.a.patch(paths[0], json=invalid)).status_code, 409)
        self.wires["alpha"].account_id = "other-synthetic-account"
        entry.usage.cache.clear()
        self.assertEqual((await self.a.get(paths[0])).status_code, 409)
        self.assertFalse(entry.manager.connected)
        await self.reconnect_account(alpha, "other-synthetic-account")
        changed = (await self.a.get(paths[0])).json()
        self.assertNotEqual(changed["epoch"], saved["epoch"])
        self.assertNotEqual(changed["scope"], saved["scope"])
        self.assertEqual(changed["data"]["pins"], [])
        self.assertEqual((await self.a.patch(paths[0], json={**body, "revision": 1})).status_code, 409)
        entry = await self.reconnect_account(alpha, "fixture-account")
        self.assertEqual((await self.a.patch(paths[0], json={**body, "revision": 1})).status_code, 409)
        body["connectionEpoch"] = entry.manager.epoch
        self.assertEqual((await self.a.patch(paths[0], json={**body, "revision": 1})).status_code, 200)
        with self.runtime.registry.repo.db() as db:
            stored = db.execute("SELECT data FROM central_preferences WHERE target_id=?", (alpha,)).fetchone()
            self.assertEqual(json.loads(stored["data"]), body["data"])
        entry.manager.on_thread_deleted(T)
        await self.runtime.thread_cleanup.drain()
        cleaned = (await self.a.get(paths[0])).json()["data"]
        self.assertEqual(cleaned, {"pins": [], "manualOrder": [], "seen": {}})
        with self.runtime.registry.repo.db() as db:
            approval = db.execute("SELECT id FROM approved_bindings WHERE target_id=?", (alpha,)).fetchone()[
                0
            ]
        self.runtime.registry.revoke(approval)
        with self.runtime.registry.repo.db() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM central_preferences WHERE target_id=?", (alpha,)).fetchone()[
                    0
                ],
                0,
            )
