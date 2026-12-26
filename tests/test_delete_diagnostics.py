import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

from codex_rc.lifecycle import DeleteBlocked, Lifecycle
from codex_rc.sessions import Conflict, SessionManager, ThreadState
from catalog_fixture import CatalogFixture
from test_management import metadata
from test_sessions import T


def side_chat(ident="side", **values):
    return (
        dict(
            metadata("notLoaded", ident),
            attachedToThreadId="fixture",
            forkedFromId="fixture",
            threadSource="tui_side_chat",
            name="Side",
        )
        | values
    )


class DeleteDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = SessionManager()
        self.manager.connected = self.manager.synchronized = True
        self.manager.rpc = AsyncMock()
        self.manager.rpc.call.side_effect = self.call
        self.service = Lifecycle(self.manager)
        self.rows = {"fixture": metadata(), "side": side_chat()}
        self.archived = {"side"}
        self.loaded = set()
        self.hidden = set()
        self.writes = []
        self.on_send = lambda: None

    async def call(self, method, params, **kwargs):
        if method == "thread/list":
            self.assertTrue(params["currentAccountOnly"])
            rows = [
                row
                for key, row in self.rows.items()
                if key not in self.hidden and (key in self.archived) == params["archived"]
            ]
            if "ancestorThreadId" in params:
                rows = [r for r in rows if r.get("parentThreadId") == params["ancestorThreadId"]]
            elif "attachedToThreadId" in params:
                rows = [r for r in rows if r.get("attachedToThreadId") == params["attachedToThreadId"]]
            else:
                rows = [r for r in rows if r["id"] in params["includedThreadIds"]]
            return {"data": rows}
        if method == "thread/read":
            self.assertFalse(params["includeTurns"])
            return {"thread": self.rows[params["threadId"]]}
        if method == "thread/loaded/list":
            return {"data": sorted(self.loaded)}
        self.assertEqual(method, "thread/delete")
        self.on_send()
        kwargs["before_send"]()
        self.writes.append(params)
        return {}

    async def delete(self, *ids):
        await self.service.change("fixture", "delete", saved_side_chat_ids=ids)

    async def test_archived_and_live_side_chats_require_exact_confirmation(self):
        self.rows["second"] = side_chat("second")
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(report["reason"], "attached_dependency")
        self.assertEqual(report["activeReferenceCount"], 0)
        self.assertEqual(len(report["items"]), 2)
        for item in report["items"]:
            self.assertTrue(item["persistent"] and item["canInclude"])
            self.assertEqual(item["title"], "Side")
            self.assertEqual(item["relation"], "attached")
        for selection in (
            (),
            ("side",),
            ("side", "second", "other"),
            ("side", "second", "side"),
            ("fixture",),
        ):
            with self.assertRaises(DeleteBlocked):
                await self.delete(*selection)
        with self.assertRaises(DeleteBlocked):
            await self.service.change("fixture", "archive", saved_side_chat_ids=("side",))
        self.assertFalse(self.writes)
        await self.delete("side", "second")
        self.assertEqual(self.writes, [{"threadId": "fixture", "savedSideChatIds": ["side", "second"]}])
        self.assertEqual(set(self.manager.removed_at), {"side", "second", "fixture"})

    async def test_mutated_attachment_and_ambiguous_status_cannot_be_confirmed(self):
        self.assertTrue((await self.service.delete_diagnostics("fixture"))["items"][0]["canInclude"])
        for values in (
            {"status": {"type": "active"}},
            {"status": {"type": "idle"}},
            {"status": {"type": "systemError"}},
            {"ephemeral": True},
            {"threadSource": "custom"},
            {"forkedFromId": "other"},
            {"attachedToThreadId": "other"},
            {"parentThreadId": "other"},
        ):
            with self.subTest(values=values):
                self.rows["side"] = side_chat(**values)
                report = await self.service.delete_diagnostics("fixture")
                self.assertFalse(any(item["canInclude"] for item in report["items"]))
                with self.assertRaises(DeleteBlocked):
                    await self.delete("side")
        self.assertFalse(self.writes)

    async def test_disallow_hidden_subtree_or_nested_attachment(self):
        for values in (
            {"parentThreadId": "side"},
            {"attachedToThreadId": "side"},
            {"parentThreadId": "fixture"},
        ):
            self.rows["nested"] = metadata("notLoaded", "nested") | values
            self.archived.add("nested")
            report = await self.service.delete_diagnostics("fixture")
            self.assertFalse(report["items"][0]["canInclude"])
            with self.assertRaises(DeleteBlocked):
                await self.delete("side")
        self.assertFalse(self.writes)

    async def test_loaded_list_and_send_race_invalidate_selection(self):
        self.loaded.add("side")
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(report["reason"], "unverifiable")
        self.assertEqual(report["items"], [])
        with self.assertRaises(DeleteBlocked):
            await self.delete("side")
        self.loaded.clear()
        self.on_send = lambda: setattr(self.manager, "last_seq", self.manager.last_seq + 1)
        with self.assertRaises(DeleteBlocked):
            await self.delete("side")
        self.on_send = lambda: self.manager.states.update(side=ThreadState("side", metadata("idle", "side")))
        with self.assertRaises(DeleteBlocked):
            await self.delete("side")
        self.assertFalse(self.writes)

    async def test_unverified_loaded_fork_or_forbidden_dependency_discloses_nothing(self):
        self.rows["fork"] = metadata("idle", "fork") | {"forkedFromId": "fixture", "name": "Private"}
        self.loaded.add("fork")
        self.manager.verified.add("fork")
        self.hidden.add("fork")
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(report["reason"], "occupied_elsewhere")
        self.assertIsNone(report["activeReferenceCount"])
        self.assertFalse(report["items"])
        self.hidden.clear()
        self.manager.allowlist = {"fixture", "fork"}
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(report["reason"], "unverifiable")
        self.assertFalse(report["items"])
        self.manager.allowlist = {"fork"}
        with self.assertRaises(KeyError):
            await self.service.delete_diagnostics("fixture")
        self.assertFalse(self.writes)

    async def test_deduplicated_active_references_hide_unrelated_rows(self):
        self.rows["fixture"] = metadata("active")
        self.rows["fork"] = metadata("idle", "fork") | {"forkedFromId": "fixture", "preview": "secret"}
        self.rows["child"] = metadata("active", "child") | {"parentThreadId": "fixture"}
        self.rows["other"] = metadata("active", "other")
        self.loaded.update(self.rows.keys() - {"side"})
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(report["activeReferenceCount"], 3)
        items = {i["threadId"]: i for i in report["items"]}
        self.assertEqual(set(items), {"fixture", "fork", "child", "side"})
        self.assertEqual(items["fork"]["relation"], "fork")
        self.assertEqual(items["fork"]["status"], "idle")
        self.assertIsNone(items["fork"]["title"])
        self.assertFalse(items["side"]["canInclude"])
        with self.assertRaises(DeleteBlocked):
            await self.delete("side")
        self.assertFalse(self.writes)

    async def test_new_epoch_invalidates_inspection(self):
        original = self.call

        async def change_epoch(method, params):
            if method == "thread/loaded/list":
                self.manager.epoch = "new"
            return await original(method, params)

        self.manager.rpc.call.side_effect = change_epoch
        with self.assertRaises(Conflict):
            await self.service.delete_diagnostics("fixture")
        self.assertFalse(self.writes)

    async def test_ignored_ancestor_filter_does_not_disclose_rows(self):
        original = self.call

        async def ignored(method, params):
            if "ancestorThreadId" in params:
                return {"data": [metadata("active", "other") | {"name": "Private"}]}
            return await original(method, params)

        self.manager.rpc.call.side_effect = ignored
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(report["reason"], "unverifiable")
        self.assertIsNone(report["activeReferenceCount"])
        self.assertFalse(report["items"])

    async def test_bounds_and_truncation_disable_confirmation(self):
        for index in range(50):
            ident = f"extra-{index}"
            self.rows[ident] = side_chat(ident)
        report = await self.service.delete_diagnostics("fixture")
        self.assertEqual(len(report["items"]), 50)
        self.assertTrue(report["truncated"])
        self.assertFalse(any(item["canInclude"] for item in report["items"]))
        with self.assertRaises(DeleteBlocked):
            await self.delete(*sorted(self.rows.keys() - {"fixture"}))
        self.assertFalse(self.writes)


class DeleteScopeApiTests(CatalogFixture):
    async def test_saved_side_chat_scope_is_fresh_and_receipt_is_not_replayed(self):
        target = self.ids[0]
        wire = self.wires["alpha"]
        epoch = self.runtime.active[target].manager.epoch
        url = f"/api/v2/targets/{target}/threads/{T}"
        child = str(uuid4())
        wire.relationships[child] = side_chat(child, attachedToThreadId=T, forkedFromId=T)
        wire.archived.add(child)
        wire.unloaded.add(child)

        report = await self.a.get(url + "/delete-diagnostics", params={"epoch": epoch})
        self.assertEqual(report.status_code, 200, report.text)
        self.assertTrue(report.json()["items"][0]["canInclude"], report.text)
        payload = {
            "connectionEpoch": epoch,
            "operationId": str(uuid4()),
            "confirmId": T,
            "savedSideChatIds": [child],
        }
        wire.relationships[child]["threadSource"] = "other"
        response = await self.a.request("DELETE", url, json=payload)
        self.assertEqual(response.json()["state"], "rejected", response.text)
        self.assertFalse(any(m == "thread/delete" for m, _ in wire.calls))

        wire.relationships[child]["threadSource"] = "tui_side_chat"
        payload["operationId"] = str(uuid4())
        for _ in range(2):
            response = await self.a.request("DELETE", url, json=payload)
            self.assertEqual(response.json()["state"], "confirmed", response.text)
        self.assertEqual(
            [p for m, p in wire.calls if m == "thread/delete"], [{"threadId": T, "savedSideChatIds": [child]}]
        )
