"""Codex RC lifecycle integration regressions using an isolated synthetic App Server fixture."""

import json
from uuid import uuid4


from test_sessions import metadata, T


from catalog_fixture import CatalogFixture


class CatalogLifecycleTests(CatalogFixture):
    async def test_new_thread_catalog_and_independent_settings_receipt(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        base = f"/api/v2/targets/{target}"
        epoch = self.runtime.active[target].manager.epoch
        path = base + "/models"
        self.assertEqual((await self.b.get(path, params={"epoch": epoch})).status_code, 404)
        self.assertEqual((await self.a.get(path, params={"epoch": "obsolete"})).status_code, 409)
        self.assertFalse(any(m == "model/list" for m, _ in wire.calls))
        models = (await self.a.get(path, params={"epoch": epoch})).json()
        self.assertEqual(models["items"][0]["supportedReasoningEfforts"][0]["reasoningEffort"], "medium")
        self.assertFalse(any(m in ("thread/start", "thread/resume") for m, _ in wire.calls))
        body = {"cwd": wire.cwd, "operationId": str(uuid4()), "connectionEpoch": epoch}
        created = (await self.a.post(base + "/threads", json=body)).json()
        ident = created["threadId"]
        rows = (await self.a.get(base + "/threads")).json()["threads"]
        fresh = next(row for row in rows if row["id"] == ident)
        self.assertGreater(fresh["initialCreatedAt"], 0)
        self.assertIsNone(fresh["lastMessageAt"])
        self.assertIsNone(fresh["lastInputAt"])
        settings = {
            "model": "fixture",
            "effort": "medium",
            "connectionEpoch": epoch,
            "operationId": str(uuid4()),
        }
        for _ in range(2):
            result = await self.a.patch(f"{base}/threads/{ident}/settings", json=settings)
            self.assertEqual(result.json().get("state"), "confirmed", result.text)
        self.assertEqual(
            [params for m, params in wire.calls if m == "thread/settings/update"],
            [{"threadId": ident, "model": "fixture", "effort": "medium"}],
        )
        self.assertEqual(sum(m == "thread/start" for m, _ in wire.calls), 1)
        self.assertFalse(any(m == "turn/start" for m, _ in wire.calls))

    async def test_new_name_survives_first_message_preview_and_lagging_catalog(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        base = f"/api/v2/targets/{target}/threads"
        manager = self.runtime.active[target].manager

        def body(**fields):
            return dict(operationId=str(uuid4()), connectionEpoch=manager.epoch, **fields)

        ident = (await self.a.post(base, json=body(cwd=wire.cwd))).json()["threadId"]
        renamed = await self.a.post(f"{base}/{ident}/rename", json=body(name="Chosen title"))
        self.assertEqual(renamed.json()["state"], "confirmed")

        async def row():
            rows = (await self.a.get(base)).json()["threads"]
            return next(r for r in rows if r["id"] == ident)

        self.assertEqual((await row())["title"], "Chosen title")
        wire.indexed_created[ident] = dict(wire.created[ident], name=None, preview="")
        self.assertGreater((await row())["initialCreatedAt"], 0)
        manager.states[ident].last_input_at = 100
        wire.indexed_created[ident]["preview"] = "First message"
        current = await row()
        self.assertEqual(current["title"], "Chosen title")
        self.assertIsNone(current["initialCreatedAt"])
        wire.created[ident]["name"] = "Later native rename"
        self.assertEqual((await row())["title"], "Later native rename")
        self.assertEqual(sum(m == "thread/name/set" for m, _ in wire.calls), 1)

    async def test_unverified_initial_settings_are_never_forwarded_or_silently_ignored(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        path = f"/api/v2/targets/{target}/threads"
        body = {
            "cwd": wire.cwd,
            "operationId": str(uuid4()),
            "connectionEpoch": self.runtime.active[target].manager.epoch,
        }
        for field, value in (
            ("model", "fixture"),
            ("effort", "high"),
            ("reasoningEffort", "high"),
            ("permissions", "fixture"),
            ("permissionProfile", "fixture"),
            ("sandbox", "fixture"),
            ("approvalPolicy", "fixture"),
            ("config", {}),
        ):
            with self.subTest(field=field):
                response = await self.a.post(path, json={**body, field: value})
                self.assertEqual(response.status_code, 422)
        self.assertFalse(any(method == "thread/start" for method, _ in wire.calls))
        response = await self.a.post(path, json=body)
        self.assertEqual(response.json()["state"], "confirmed")
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/start"], [{"cwd": wire.cwd}]
        )
        self.assertFalse(any(method in {"thread/settings/update", "turn/start"} for method, _ in wire.calls))

    async def test_target_create_checks_directory_and_never_replays(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch

        def body(cwd="/workspace/test", **extra):
            return {"cwd": cwd, "operationId": str(uuid4()), "connectionEpoch": epoch, **extra}

        self.assertEqual((await self.b.post(base + "/threads", json=body())).status_code, 404)
        self.assertEqual(
            (await self.a.post(base + "/threads", json=body(connectionEpoch="stale"))).status_code, 409
        )
        bad = await self.a.post(base + "/threads", json=body("/workspace/unknown"))
        self.assertEqual(bad.json()["state"], "rejected")
        self.assertFalse(any(method == "fs/getMetadata" for method, _ in wire.calls))
        wire.directory_info = {"isDirectory": True, "isFile": False, "isSymlink": True}
        self.assertEqual((await self.a.post(base + "/threads", json=body())).json()["state"], "rejected")
        self.assertFalse(any(method == "thread/start" for method, _ in wire.calls))
        wire.directory_info["isSymlink"] = False
        payload = body()
        created = (await self.a.post(base + "/threads", json=payload)).json()
        self.assertEqual(created["state"], "confirmed")
        ident = created["threadId"]
        self.assertNotEqual(ident, T)
        self.assertEqual((await self.a.post(base + "/threads", json=payload)).json(), created)
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/start"],
            [{"cwd": "/workspace/test"}],
        )
        self.assertFalse(any(method == "turn/start" for method, _ in wire.calls))
        self.assertFalse(any(method == "thread/start" for method, _ in self.wires["beta"].calls))
        self.assertEqual(
            (await self.a.get(base + "/threads/" + ident + "/control")).json()["thread"]["id"], ident
        )
        catalog = (await self.a.get(base + "/threads")).json()
        self.assertIn(ident, {row["id"] for row in catalog["threads"]})
        self.assertIn(ident, catalog["loadedIds"])
        self.assertEqual((await self.a.get(base + "/operations")).json()["items"][0], created)
        self.assertEqual(
            (await self.a.get(base + "/operations", params={"threadId": ident})).json()["items"], [created]
        )
        wire.fail_create = True
        fail_body = body()
        unknown = (await self.a.post(base + "/threads", json=fail_body)).json()
        self.assertEqual(unknown["state"], "unknown")
        self.assertIsNone(unknown["threadId"])
        count = sum(method == "thread/start" for method, _ in wire.calls)
        self.assertEqual((await self.a.post(base + "/threads", json=fail_body)).json(), unknown)
        self.assertEqual((await self.a.post(base + "/threads", json=body())).status_code, 409)
        self.assertEqual(sum(method == "thread/start" for method, _ in wire.calls), count)
        self.assertEqual(
            (
                await self.b.post(base + "/operations/" + unknown["operationId"] + "/review", json={})
            ).status_code,
            404,
        )
        reviewed = (
            await self.a.post(base + "/operations/" + unknown["operationId"] + "/review", json={})
        ).json()
        self.assertTrue(reviewed["reviewed"])

    async def test_target_lifecycle_simulated_only_and_confirmed_scope(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch

        def body(**extra):
            return {"operationId": str(uuid4()), "connectionEpoch": epoch, **extra}

        self.assertEqual((await self.b.post(base + "/rename", json=body(name="Renamed"))).status_code, 404)
        renamed = (await self.a.post(base + "/rename", json=body(name="Renamed"))).json()
        self.assertEqual(renamed["state"], "confirmed")
        self.assertEqual(wire.name, "Renamed")
        wire.active_turn = "fixture-active"
        self.assertEqual((await self.a.post(base + "/archive", json=body())).json()["state"], "rejected")
        self.assertEqual(
            (await self.a.request("DELETE", base, json=body(confirmId=T))).json()["state"], "rejected"
        )
        self.assertFalse(any(method in {"thread/archive", "thread/delete"} for method, _ in wire.calls))
        wire.active_turn = None
        archived = (await self.a.post(base + "/archive", json=body())).json()
        self.assertEqual(archived["state"], "confirmed")
        self.assertIn(T, wire.archived)
        restored = (await self.a.post(base + "/unarchive", json=body())).json()
        self.assertEqual(restored["state"], "confirmed")
        self.assertNotIn(T, wire.archived)
        self.assertEqual(
            (await self.a.request("DELETE", base, json=body(confirmId="wrong"))).status_code, 422
        )
        payload = body(confirmId=T)
        deleted = (await self.a.request("DELETE", base, json=payload)).json()
        self.assertEqual(deleted["state"], "confirmed")
        self.assertEqual((await self.a.request("DELETE", base, json=payload)).json(), deleted)
        self.assertEqual(
            [params for method, params in wire.calls if method == "thread/delete"], [{"threadId": T}]
        )
        self.assertFalse(any(method == "thread/delete" for method, _ in self.wires["beta"].calls))

    async def test_delete_preflight_counts_related_live_references_only(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        base = f"/api/v2/targets/{target}"
        epoch = self.runtime.active[target].manager.epoch
        child, fork, unrelated, attached = (str(uuid4()) for _ in range(4))
        wire.relationships = {
            child: dict(metadata(child, {"type": "active"}), parentThreadId=T),
            fork: dict(metadata(fork, {"type": "idle"}), forkedFromId=T),
            unrelated: metadata(unrelated, {"type": "active"}),
            attached: dict(metadata(attached, {"type": "notLoaded"}), attachedToThreadId=T),
        }
        wire.archived.add(attached)
        wire.unloaded.add(attached)

        diagnostics = base + "/threads/" + T + "/delete-diagnostics"
        self.assertEqual((await self.b.get(diagnostics, params={"epoch": epoch})).status_code, 404)
        self.assertEqual((await self.a.get(diagnostics, params={"epoch": "obsolete"})).status_code, 409)
        check = await self.a.get(diagnostics, params={"epoch": epoch})
        self.assertEqual(check.status_code, 200, check.text)
        report = check.json()
        self.assertEqual(report["activeReferenceCount"], 2)
        self.assertEqual(report["reason"], "active_references")
        by_id = {i["threadId"]: i for i in report["items"]}
        self.assertEqual(by_id[child]["relation"], "descendant")
        self.assertEqual(by_id[fork]["status"], "idle")
        self.assertNotIn(unrelated, by_id)
        self.assertFalse(any(i["canInclude"] for i in report["items"]))
        self.assertFalse(
            any(m in {"thread/resume", "thread/delete", "turn/interrupt"} for m, _ in wire.calls)
        )

        def attempt():
            return {"connectionEpoch": epoch, "operationId": str(uuid4()), "confirmId": T}

        payload = attempt()
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=payload)).json()
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(result["deleteBlock"], {"reason": "active_references", "activeReferenceCount": 2})
        self.assertNotIn(child, json.dumps(result))
        self.assertNotIn(fork, json.dumps(result))
        self.assertEqual(
            (await self.a.request("DELETE", base + "/threads/" + T, json=payload)).json(), result
        )
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))
        self.assertFalse(any(m == "turn/interrupt" for m, _ in wire.calls))

        # Both live references are released, but an archived attached thread
        # remains a durable dependency even with zero active references.
        wire.relationships[child]["status"] = {"type": "notLoaded"}
        wire.relationships[fork]["status"] = {"type": "notLoaded"}
        wire.unloaded.update({child, fork})
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=attempt())).json()
        self.assertEqual(result["deleteBlock"], {"reason": "attached_dependency", "activeReferenceCount": 0})
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))

        # The count is recomputed for every explicit attempt. A native external
        # writer can still deny deletion even when the observable count is zero.
        wire.relationships.pop(attached)
        wire.fail_delete = {"code": -32600, "message": f"thread {child} already has an active writer"}
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=attempt())).json()
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(
            result["deleteBlock"], {"reason": "occupied_elsewhere", "activeReferenceCount": None}
        )
        self.assertEqual(sum(m == "thread/delete" for m, _ in wire.calls), 1)
        wire.fail_delete = False
        # Simulation only: zero observable references, native confirmation.
        result = (await self.a.request("DELETE", base + "/threads/" + T, json=attempt())).json()
        self.assertEqual(result["state"], "confirmed")
        self.assertIn(T, wire.deleted)
        self.assertFalse(any(m == "thread/delete" for m, _ in self.wires["beta"].calls))

    async def test_batch_delete_reports_occupancy_without_submitting_native_delete(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        child = str(uuid4())
        wire.relationships[child] = dict(metadata(child, {"type": "idle"}), parentThreadId=T)
        response = await self.a.post(
            f"/api/v2/targets/{target}/batch",
            json={
                "connectionEpoch": epoch,
                "batchId": str(uuid4()),
                "action": "delete",
                "confirmed": True,
                "items": [{"threadId": T, "operationId": str(uuid4())}],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["items"][0]
        self.assertEqual(item["state"], "rejected")
        self.assertEqual(item["deleteBlock"], {"reason": "active_references", "activeReferenceCount": 1})
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))

    async def test_native_delete_refusals_are_rejected_without_unknown_block(self):
        target = self.ids[0]
        base = f"/api/v2/targets/{target}/threads/{T}"
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        dependency = "11111111-2222-3333-4444-555555555555"
        refusals = [
            f"thread {dependency} already has an active writer",
            "live internal threads can only be removed by their owner",
            f"cannot delete thread while attached thread {dependency} exists; delete the attached thread first",
            f"cannot delete thread {dependency}: forked history still references it",
            f"thread is not persisted and cannot be deleted: {dependency}",
        ]
        for i, message in enumerate(refusals, 1):
            wire.fail_delete = {"code": -32600, "message": message}
            payload = {"connectionEpoch": epoch, "operationId": str(uuid4()), "confirmId": T}
            response = await self.a.request("DELETE", base, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["state"], "rejected")
            self.assertNotIn(dependency, response.text)
            self.assertEqual((await self.a.request("DELETE", base, json=payload)).json(), response.json())
            self.assertEqual(sum(method == "thread/delete" for method, _ in wire.calls), i)
            self.assertNotIn(T, wire.deleted)
        # The numeric invalid-request code alone is not conclusive: the store
        # can fail later during a partial deletion. Preserve the old hard guard.
        wire.fail_delete = {"code": -32600, "message": "failed to locate thread id after initial cleanup"}
        payload = {"connectionEpoch": epoch, "operationId": str(uuid4()), "confirmId": T}
        response = await self.a.request("DELETE", base, json=payload)
        self.assertEqual(response.json()["state"], "unknown")
        self.assertEqual((await self.a.request("DELETE", base, json=payload)).json(), response.json())
        next_payload = {**payload, "operationId": str(uuid4())}
        self.assertEqual((await self.a.request("DELETE", base, json=next_payload)).status_code, 409)
        self.assertEqual(sum(method == "thread/delete" for method, _ in wire.calls), len(refusals) + 1)
        self.assertNotIn(T, wire.deleted)
        self.assertFalse(any(m == "thread/delete" for m, _ in self.wires["beta"].calls))

    async def test_batch_unknown_stops_and_history_cursor_scoped(self):
        alpha, beta = self.ids
        base = f"/api/v2/targets/{alpha}"
        epoch = self.runtime.active[alpha].manager.epoch
        created = (
            await self.a.post(
                base + "/threads",
                json={"connectionEpoch": epoch, "operationId": str(uuid4()), "cwd": "/workspace/test"},
            )
        ).json()["threadId"]
        body = {
            "connectionEpoch": epoch,
            "batchId": str(uuid4()),
            "action": "delete",
            "confirmed": True,
            "items": [
                {"threadId": T, "operationId": str(uuid4())},
                {"threadId": created, "operationId": str(uuid4())},
            ],
        }
        self.assertEqual((await self.b.post(base + "/batch", json=body)).status_code, 404)
        self.assertEqual(
            (await self.a.post(base + "/batch", json={**body, "confirmed": False})).status_code, 422
        )
        self.wires["alpha"].fail_delete = True
        result = (await self.a.post(base + "/batch", json=body)).json()
        self.assertEqual([r["state"] for r in result["items"]], ["unknown", "skipped"])
        calls = [p for method, p in self.wires["alpha"].calls if method == "thread/delete"]
        self.assertEqual(calls, [{"threadId": T}])
        self.assertEqual((await self.a.post(base + "/batch", json=body)).json(), result)
        receipt = base + "/batches/" + body["batchId"]
        self.assertEqual((await self.a.get(receipt)).json(), result)
        self.assertEqual((await self.b.get(receipt)).status_code, 404)
        self.assertEqual([p for method, p in self.wires["alpha"].calls if method == "thread/delete"], calls)
        history = (await self.a.get(base + "/operation-history", params={"limit": 1})).json()
        self.assertEqual(history["items"][0]["state"], "unknown")
        self.assertTrue(history["nextCursor"])
        second = (
            await self.a.get(
                base + "/operation-history", params={"limit": 1, "cursor": history["nextCursor"]}
            )
        ).json()
        self.assertEqual(second["items"][0]["action"], "create")
        self.assertEqual(
            (
                await self.a.get(
                    f"/api/v2/targets/{beta}/operation-history", params={"cursor": history["nextCursor"]}
                )
            ).status_code,
            409,
        )
        self.assertEqual((await self.b.get(base + "/operation-history")).status_code, 404)
        self.assertFalse(any(m == "thread/delete" for m, _ in self.wires["beta"].calls))
