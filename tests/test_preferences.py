import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from codex_rc.auth import Auth
from codex_rc.preferences import Preferences, PreferenceWrite
from codex_rc.sessions import SessionManager, Conflict
from codex_rc.events import state_event


class PreferenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.auth = Auth("synthetic-fixture-password")
        self.addCleanup(self.auth.close)
        self.manager = SessionManager(Path("/unused"))
        self.manager.connected = self.manager.synchronized = True
        self.manager.rpc = AsyncMock()
        self.manager.verified = {"own"}
        self.manager.rpc.call.return_value = {"data": []}
        self.usage = AsyncMock()
        self.usage.account_scope.return_value = "fixture-account-a"
        self.prefs = Preferences(self.auth, self.manager, self.usage)

    async def test_shared_revision_conflict_and_scope(self):
        first = await self.prefs.read()
        self.assertEqual(first["revision"], 0)
        data = {
            "pins": ["own", "unverified"],
            "manualOrder": ["unverified", "own", "own"],
            "groups": [{"id": "group", "label": "Fixture"}],
            "assignments": {"own": "group"},
        }
        body = PreferenceWrite.model_validate({"revision": 0, "data": data})
        saved = await self.prefs.write(body)
        self.assertEqual(saved["data"]["pins"], ["own"])
        self.assertEqual(saved["data"]["manualOrder"], ["own"])
        self.assertEqual(saved["revision"], 1)
        duplicate = await self.prefs.read()
        self.assertEqual(saved, duplicate)
        with self.assertRaises(Conflict):
            await self.prefs.write(body)
        self.usage.account_scope.return_value = "fixture-account-b"
        other = await self.prefs.read()
        self.assertNotEqual(saved["scope"], other["scope"])
        self.assertEqual(other["data"]["pins"], [])

    async def test_expected_scope_and_epoch_protect_same_revision(self):
        original = await self.prefs.read()
        body = PreferenceWrite.model_validate(
            {
                "scope": original["scope"],
                "connectionEpoch": self.manager.epoch,
                "revision": original["revision"],
                "data": {"pins": ["own"]},
            }
        )
        self.usage.account_scope.return_value = "fixture-account-b"
        with self.assertRaises(Conflict):
            await self.prefs.write(body)
        self.assertEqual((await self.prefs.read())["data"]["pins"], [])
        self.usage.account_scope.return_value = "fixture-account-a"
        epoch = self.manager.epoch
        self.manager.epoch = "other-epoch"
        with self.assertRaises(Conflict):
            await self.prefs.write(body)
        self.assertEqual((await self.prefs.read())["revision"], 0)
        self.manager.epoch = epoch
        self.assertEqual((await self.prefs.write(body))["data"]["pins"], ["own"])

    async def test_tags_scope_legacy_clients_and_prune(self):
        tag = {"id": "project-a", "label": "Fixture project", "color": "green", "symbol": "★"}
        saved = await self.prefs.write(
            PreferenceWrite.model_validate(
                {
                    "revision": 0,
                    "data": {
                        "tags": [tag],
                        "tagAssignments": {"own": ["project-a"], "unverified": ["project-a"]},
                    },
                }
            )
        )
        self.assertEqual(saved["data"]["tagAssignments"], {"own": ["project-a"]})
        self.assertEqual(saved["data"]["tags"], [tag])
        old = await self.prefs.write(
            PreferenceWrite.model_validate({"revision": 1, "data": {"pins": ["own"]}})
        )
        self.assertEqual(old["data"]["tags"], [tag])
        self.assertEqual(old["data"]["tagAssignments"], {"own": ["project-a"]})
        with self.assertRaises(Conflict):
            await self.prefs.write(
                PreferenceWrite.model_validate(
                    {
                        "revision": 2,
                        "data": {"tags": [tag], "tagAssignments": {"own": ["missing"]}},
                    }
                )
            )
        self.prefs.remove_thread("own")
        self.assertEqual((await self.prefs.read())["data"]["tagAssignments"], {})
        self.usage.account_scope.return_value = "other-account"
        self.assertEqual((await self.prefs.read())["data"]["tags"], [])

    async def test_manual_order_preserved_for_old_client_and_removed_on_delete(self):
        saved = await self.prefs.write(
            PreferenceWrite.model_validate({"revision": 0, "data": {"manualOrder": ["own"]}})
        )
        self.assertEqual(saved["data"]["manualOrder"], ["own"])
        saved = await self.prefs.write(
            PreferenceWrite.model_validate({"revision": 1, "data": {"pins": ["own"]}})
        )
        self.assertEqual(saved["data"]["manualOrder"], ["own"])
        self.prefs.remove_thread("own")
        updated = await self.prefs.read()
        self.assertEqual(updated["data"]["manualOrder"], [])
        self.assertEqual(updated["revision"], 3)

    async def test_directory_client_writes_preserve_legacy_groups_without_using_them(self):
        await self.prefs.write(
            PreferenceWrite.model_validate(
                {
                    "revision": 0,
                    "data": {
                        "groups": [{"id": "legacy", "label": "Old group"}],
                        "assignments": {"own": "legacy"},
                    },
                }
            )
        )
        saved = await self.prefs.write(
            PreferenceWrite.model_validate({"revision": 1, "data": {"pins": ["own"], "hidden": []}})
        )
        self.assertEqual(saved["data"]["pins"], ["own"])
        self.assertEqual(saved["data"]["groups"], [{"id": "legacy", "label": "Old group"}])
        self.assertEqual(saved["data"]["assignments"], {"own": "legacy"})

    async def test_restricted_scope_cannot_overwrite_shared_preferences(self):
        self.manager.allowlist = frozenset({"own"})
        with self.assertRaises(Conflict):
            await self.prefs.write(PreferenceWrite.model_validate({"revision": 0, "data": {"pins": ["own"]}}))


class EventTests(unittest.TestCase):
    def test_delta_removal_generation_and_revision(self):
        a = {
            "epoch": "a",
            "revision": 1,
            "threads": [{"id": "one", "title": "Old"}, {"id": "two"}],
            "connected": True,
            "restricted": False,
        }
        b = a | {
            "revision": 4,
            "catalogRevision": 2,
            "threads": [{"id": "one", "title": "New"}, {"id": "three"}],
        }
        self.assertEqual(state_event(None, a)["type"], "state.snapshot")
        event = state_event(a, b)
        self.assertEqual(event["baseRevision"], 1)
        self.assertEqual(event["revision"], 4)
        self.assertEqual(event["data"]["catalogRevision"], 2)
        self.assertEqual(event["data"]["removed"], ["two"])
        self.assertEqual([t["id"] for t in event["data"]["threads"]], ["one", "three"])
        self.assertEqual(state_event(a, b | {"epoch": "b"})["type"], "state.snapshot")
