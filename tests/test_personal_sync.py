"""Account-wide reading preferences and device isolation with synthetic targets."""

import asyncio
import json
import sqlite3
import threading
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from catalog_fixture import CatalogFixture
from codex_rc.server import appearance
from codex_rc.server.personal import personal_db
from test_sessions import T

SETTINGS = dict(
    theme="system",
    chatWidth=90,
    statusFields=["model"],
    renderAllMessages=False,
    autoInteractionPopup=True,
    terminalPasteEnter=True,
    confirmSystemPaste=True,
)
APPEARANCE = "/api/v2/appearance"
MENU_ORDER = "pin rename mute copyId search details plan goal children copyResume unarchive delete".split()


class PersonalSchemaTests(TestCase):
    def test_interrupted_first_open_does_not_publish_a_partial_schema(self):
        connect = sqlite3.connect

        def interrupted(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_authorizer(
                lambda action, table, *_: (
                    sqlite3.SQLITE_DENY
                    if action == sqlite3.SQLITE_CREATE_TABLE and table == "reading"
                    else sqlite3.SQLITE_OK
                )
            )
            return db

        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            with patch.object(sqlite3, "connect", interrupted), self.assertRaises(HTTPException) as failure:
                with personal_db(path):
                    self.fail("partial schema exposed")
            self.assertEqual(failure.exception.status_code, 503)
            with closing(connect(path.with_name("state.personal.sqlite3"))) as db:
                self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master").fetchone())
            with personal_db(path) as writer:
                writer.execute("BEGIN IMMEDIATE")
                with personal_db(path, timeout=0) as reader:
                    self.assertIsNone(reader.execute("SELECT 1 FROM thread_deletions").fetchone())


class PersonalSyncTests(CatalogFixture):
    async def setting(self, revision, enabled):
        body = dict(revision=revision, settings=dict(SETTINGS, syncReading=enabled))
        result = await self.a.put(APPEARANCE, json=body)
        self.assertEqual(result.status_code, 200, result.text)

    async def test_session_menu_validates_both_lists_and_preserves_them_for_older_clients(self):
        async def save(revision, expected=200, **menu):
            change = dict(revision=revision, settings=dict(SETTINGS, **menu))
            response = await self.a.put(APPEARANCE, json=change)
            self.assertEqual(response.status_code, expected, response.text)

        actions = MENU_ORDER[4:] + MENU_ORDER[:4]
        order = list(reversed(MENU_ORDER))
        await save(0, sessionMenuActions=actions)
        await save(1, sessionMenuOrder=order)
        for invalid in (["plan", "plan"], ["terminal"], ["copyID"], [1], None, "plan"):
            with self.subTest(invalid=invalid):
                await save(2, 422, sessionMenuActions=invalid)
        for invalid in (None, [], order[:-1], order + ["mute"], order[:-1] + ["mute"], order[:-1] + ["x"]):
            with self.subTest(invalid=invalid):
                await save(2, 422, sessionMenuOrder=invalid)
        await self.setting(2, False)
        view = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(view["settings"]["sessionMenuActions"], actions)
        self.assertEqual(view["settings"]["sessionMenuOrder"], order)
        self.assertFalse(view["settings"]["syncReading"])
        self.assertEqual((await self.b.get(APPEARANCE)).json(), {"revision": 0, "settings": None})
        other = replace(self.identity, workspace_id="another-workspace")
        self.assertIsNone(appearance.account_appearance(self.app.state.repository.path, other).settings)
        await save(3, sessionMenuActions=[])
        await self.setting(4, True)
        settings = (await self.a.get(APPEARANCE)).json()["settings"]
        self.assertEqual(settings["sessionMenuActions"], [])
        self.assertEqual(settings["sessionMenuOrder"], order)

    async def test_plan_stage_order_defaults_on_an_existing_database_and_survives_legacy_clients(self):
        await self.setting(0, False)
        with personal_db(self.app.state.repository.path) as db:
            db.execute("DROP TABLE plan_preferences")
        initial = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(initial["settings"]["planStageOrder"], "reverse")
        initial["settings"]["planStageOrder"] = "unfinished"
        saved = await self.a.put(APPEARANCE, json=initial)
        self.assertEqual(saved.status_code, 200, saved.text)
        await self.setting(2, True)
        current = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(current["settings"]["planStageOrder"], "unfinished")
        self.assertTrue(current["settings"]["syncReading"])
        current["settings"]["planStageOrder"] = "reverse"
        self.assertEqual((await self.a.put(APPEARANCE, json=current)).status_code, 200)
        self.assertEqual((await self.a.get(APPEARANCE)).json()["settings"]["planStageOrder"], "reverse")

    async def test_chat_controls_on_existing_database_allow_independent_and_empty_choices(self):
        await self.setting(0, False)
        database = self.app.state.repository.path
        with personal_db(database) as db:
            db.execute("DROP TABLE chat_controls")
        default = (await self.a.get(APPEARANCE)).json()["settings"]
        self.assertEqual(default["chatSwipeLeft"], "plan")
        self.assertEqual(default["chatButtons"], ["plan", "terminal", "planMode"])
        for revision, controls in enumerate([dict(chatButtons=[]), dict(chatSwipeLeft="menu")], 1):
            change = dict(revision=revision, settings=dict(SETTINGS, **controls))
            saved = await self.a.put(APPEARANCE, json=change)
            self.assertEqual(saved.status_code, 200, saved.text)
        # A legacy save omits both fields, unlike explicitly hiding every button.
        await self.setting(3, True)
        settings = (await self.a.get(APPEARANCE)).json()["settings"]
        self.assertEqual(settings["chatSwipeLeft"], "menu")
        self.assertEqual(settings["chatButtons"], [])
        self.assertTrue(settings["syncReading"])
        await self.b.put(APPEARANCE, json=dict(revision=0, settings=SETTINGS))
        self.assertEqual((await self.b.get(APPEARANCE)).json()["settings"], default | {"syncReading": True})
        other = replace(self.identity, workspace_id="another-workspace")
        change = appearance.AppearanceChange(revision=0, settings=SETTINGS)
        other_settings = appearance.account_appearance(database, other, change).settings
        self.assertEqual(other_settings.chatSwipeLeft, "plan")
        self.assertEqual(other_settings.chatButtons, default["chatButtons"])
        self.assertEqual((await self.a.get(APPEARANCE)).json()["settings"], settings)

    async def test_previous_server_can_read_and_write_appearance_without_losing_new_preferences(self):
        scope = self.identity.workspace_id, self.identity.user_id
        order = list(reversed(MENU_ORDER))
        settings = dict(
            SETTINGS,
            sessionMenuOrder=order,
            sessionMenuActions=["goal", "plan"],
            planStageOrder="forward",
            chatSwipeLeft="menu",
            chatButtons=["planMode"],
        )
        saved = await self.a.put(APPEARANCE, json=dict(revision=0, settings=settings))
        self.assertEqual(saved.status_code, 200)
        with personal_db(self.app.state.repository.path) as db:
            row = db.execute("SELECT data FROM appearance WHERE workspace=? AND user=?", scope).fetchone()
            data = json.loads(row[0])
            self.assertNotIn("sessionMenuActions", data["settings"])
            self.assertNotIn("sessionMenuOrder", data["settings"])
            self.assertNotIn("planStageOrder", data["settings"])
            self.assertNotIn("chatSwipeLeft", data["settings"])
            self.assertNotIn("chatButtons", data["settings"])
            # The previous executable knows only the appearance row and its revision.
            data["revision"] += 1
            data["settings"]["chatWidth"] = 80
            db.execute(
                "UPDATE appearance SET data=? WHERE workspace=? AND user=?", (json.dumps(data), *scope)
            )
        view = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(view["revision"], 2)
        self.assertEqual(view["settings"]["chatWidth"], 80)
        self.assertEqual(view["settings"]["sessionMenuActions"], ["goal", "plan"])
        self.assertEqual(view["settings"]["sessionMenuOrder"], order)
        self.assertEqual(view["settings"]["planStageOrder"], "forward")
        self.assertEqual(view["settings"]["chatSwipeLeft"], "menu")
        self.assertEqual(view["settings"]["chatButtons"], ["planMode"])

    async def test_failed_chat_controls_write_rolls_back_other_preferences_and_revision(self):
        await self.setting(0, True)
        before = (await self.a.get(APPEARANCE)).json()
        with personal_db(self.app.state.repository.path) as db:
            db.execute("""CREATE TRIGGER fail_controls BEFORE INSERT ON chat_controls
                          BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
        settings = dict(
            SETTINGS, chatButtons=[], chatSwipeLeft="menu", planStageOrder="forward", sessionMenuActions=[]
        )
        result = await self.a.put(APPEARANCE, json=dict(revision=1, settings=settings))
        self.assertEqual(result.status_code, 503)
        self.assertEqual((await self.a.get(APPEARANCE)).json(), before)

    async def test_failed_menu_storage_does_not_commit_any_part_of_the_settings_change(self):
        await self.setting(0, False)
        before = (await self.a.get(APPEARANCE)).json()
        with personal_db(self.app.state.repository.path) as db:
            db.execute("""CREATE TRIGGER fail_menu BEFORE INSERT ON session_menus
                          BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
        settings = dict(SETTINGS, sessionMenuActions=[], syncReading=True)
        response = await self.a.put(APPEARANCE, json=dict(revision=1, settings=settings))
        self.assertEqual(response.status_code, 503)
        self.assertEqual((await self.a.get(APPEARANCE)).json(), before)

    async def test_reading_disabled_rejects_stale_tabs_and_preserves_progress(self):
        base = f"/api/v2/targets/{self.ids[0]}"
        prefs = (await self.a.get(base + "/preferences")).json()
        path = base + f"/threads/{T}/reading?scope={prefs['scope']}&epoch={prefs['epoch']}"
        mark = dict(turn="turn", item="reply", width=420, offset=-250, pages=1, block=3, fraction=0.3)
        saved = await self.a.patch(path, json=dict(revision=0, mark=mark))
        self.assertEqual(saved.json(), dict(revision=1, mark=mark))
        conflict = await self.a.patch(path, json=dict(revision=0, mark=None))
        self.assertEqual(conflict.json()["code"], "READING_POSITION_CHANGED")
        await self.setting(0, False)
        for result in (await self.a.get(path), await self.a.patch(path, json=dict(revision=1, mark=None))):
            self.assertEqual(result.status_code, 409)
            self.assertEqual(result.json()["code"], "READING_SYNC_DISABLED")
            self.assertNotIn("mark", result.json())
        self.assertEqual((await self.a.get(path + "invalid")).json()["code"], "STALE_SCOPE")
        await self.setting(1, True)
        self.assertEqual((await self.a.get(path)).json(), saved.json())

    async def test_read_appearance_while_personal_database_has_writer(self):
        await self.setting(0, True)
        with personal_db(self.app.state.repository.path) as db:
            db.execute("BEGIN IMMEDIATE")
            view = await self.a.get(APPEARANCE)
            self.assertEqual(view.status_code, 200, view.text)
            self.assertEqual(view.json()["revision"], 1)

    async def test_stored_legacy_popup_settings_migrate_without_taking_a_write_lock(self):
        scope = self.identity.workspace_id, self.identity.user_id
        path = self.app.state.repository.path
        sessions = [{"target": self.ids[0], "threadId": T}]
        for automatic in (True, False):
            legacy = dict(SETTINGS, autoInteractionPopup=automatic, popupExceptions=sessions)
            data = json.dumps(dict(revision=4, statusFieldsVersion=2, settings=legacy))
            with personal_db(path) as db:
                db.execute("INSERT OR REPLACE INTO appearance VALUES(?,?,?)", (*scope, data))
            with personal_db(path) as blocker, patch.object(appearance, "read", side_effect=AssertionError):
                blocker.execute("BEGIN IMMEDIATE")
                view = (await self.a.get(APPEARANCE)).json()
            settings = view["settings"]
            self.assertEqual(view["revision"], 4)
            self.assertEqual(settings["mutedSessions"], sessions if automatic else [])
            self.assertEqual(settings["popupExceptions"], [])
            self.assertEqual(settings["sessionMenuActions"], ["plan", "goal", "children", "copyResume"])
            # A client without the new field still persists the converted list on its next save.
            settings.pop("mutedSessions")
            saved = await self.a.put(APPEARANCE, json=dict(revision=4, settings=settings))
            self.assertEqual(saved.status_code, 200, saved.text)
            with personal_db(path) as db:
                row = db.execute("SELECT data FROM appearance WHERE workspace=? AND user=?", scope).fetchone()
            self.assertEqual(json.loads(row[0])["settings"]["mutedSessions"], sessions if automatic else [])

    async def test_appearance_does_not_run_sqlite_on_the_event_loop(self):
        workers = set()
        original = appearance.personal_db

        def observe(*args, **kwargs):
            workers.add(threading.get_ident())
            return original(*args, **kwargs)

        with patch.object(appearance, "personal_db", observe):
            await self.setting(0, True)
            self.assertEqual((await self.a.get(APPEARANCE)).status_code, 200)
        self.assertTrue(workers)
        self.assertNotIn(threading.get_ident(), workers)

    async def test_pending_writer_does_not_delay_another_user_and_rechecks_login(self):
        await self.setting(0, True)
        repo = self.app.state.repository
        waiting = asyncio.Event()
        loop = asyncio.get_running_loop()

        @contextmanager
        def observe(*args, **kwargs):
            with personal_db(*args, **kwargs) as db:

                def trace(sql):
                    if sql == "BEGIN IMMEDIATE":
                        loop.call_soon_threadsafe(waiting.set)

                db.set_trace_callback(trace)
                yield db

        with patch.object(appearance, "personal_db", observe), personal_db(repo.path) as blocker:
            blocker.execute("BEGIN IMMEDIATE")
            change = dict(revision=1, settings=dict(SETTINGS, syncReading=False))
            task = asyncio.create_task(self.a.put(APPEARANCE, json=change))
            await asyncio.wait_for(waiting.wait(), timeout=2)
            other = await self.b.get(APPEARANCE)
            self.assertEqual(other.json(), {"revision": 0, "settings": None})
            self.assertFalse(task.done())
            with repo.db(write=True) as auth:
                auth.execute("DELETE FROM web_sessions WHERE user_id=?", (self.identity.user_id,))
        self.assertEqual((await task).status_code, 403)
        view = appearance.account_appearance(repo.path, self.identity)
        self.assertEqual(view.revision, 1)
        self.assertTrue(view.settings.syncReading)

    async def test_malformed_appearance_never_defaults_to_reading_enabled(self):
        await self.setting(0, False)
        base = f"/api/v2/targets/{self.ids[0]}"
        prefs = (await self.a.get(base + "/preferences")).json()
        path = base + f"/threads/{T}/reading?scope={prefs['scope']}&epoch={prefs['epoch']}"
        for value in ("null", "{}", "[1]", "{"):
            with self.subTest(value=value):
                with personal_db(self.app.state.repository.path) as db:
                    db.execute("UPDATE appearance SET data=?", (value,))
                self.assertEqual((await self.a.get(APPEARANCE)).status_code, 503)
                self.assertEqual((await self.a.get(path)).status_code, 503)

    async def test_concurrent_appearance_cas_commits_once(self):
        async def save(theme, swipe, buttons):
            data = dict(
                revision=0, settings=dict(SETTINGS, theme=theme, chatSwipeLeft=swipe, chatButtons=buttons)
            )
            return await self.a.put(APPEARANCE, json=data)

        responses = await asyncio.gather(save("dark", "plan", ["plan"]), save("light", "menu", []))
        self.assertEqual(sorted(r.status_code for r in responses), [200, 409])
        view = (await self.a.get(APPEARANCE)).json()
        self.assertEqual(view, next(r.json() for r in responses if r.status_code == 200))
