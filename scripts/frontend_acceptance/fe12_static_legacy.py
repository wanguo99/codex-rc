"""Isolated ASGI+SQLite observations for W24-788/794. Run from repository root."""

from collections import Counter
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

NAMES = [
    "test_personal_sync.PersonalSyncTests.test_" + suffix
    for suffix in (
        "plan_stage_order_defaults_on_an_existing_database_and_survives_legacy_clients",
        "chat_controls_on_existing_database_allow_independent_and_empty_choices",
        "previous_server_can_read_and_write_appearance_without_losing_new_preferences",
        "failed_chat_controls_write_rolls_back_other_preferences_and_revision",
        "concurrent_appearance_cas_commits_once",
    )
] + ["test_web_accounts.WebTests.test_personal_appearance_shared_across_devices"]


def additional():
    from catalog_fixture import CatalogFixture
    from test_personal_sync import APPEARANCE, SETTINGS

    class Legacy(CatalogFixture):
        async def test_omitted_fields_and_failed_updates(self):
            async def put(revision, **extra):
                return await self.a.put(
                    APPEARANCE, json=dict(revision=revision, settings=dict(SETTINGS, **extra))
                )

            first = await put(0, planStageOrder="unfinished", chatSwipeLeft="menu", chatButtons=[])
            self.assertEqual(first.status_code, 200)
            saved = await put(1, syncReading=False)
            self.assertEqual(saved.status_code, 200)
            latest = (await self.a.get(APPEARANCE)).json()
            self.assertEqual(latest, saved.json())
            self.assertEqual(latest["revision"], 2)
            self.assertEqual(latest["settings"]["planStageOrder"], "unfinished")
            self.assertEqual(latest["settings"]["chatSwipeLeft"], "menu")
            self.assertEqual(latest["settings"]["chatButtons"], [])
            self.assertFalse(latest["settings"]["syncReading"])
            stale = await put(1, planStageOrder="forward", chatSwipeLeft="plan", chatButtons=["plan"])
            self.assertEqual(stale.status_code, 409)
            self.assertEqual((await self.a.get(APPEARANCE)).json(), latest)
            for field, values in {
                "planStageOrder": [None, "unknown", 1],
                "chatSwipeLeft": [None, "terminal", True],
                "chatButtons": [None, "plan", ["menu"], ["plan"] * 2, ["terminal"] * 4],
            }.items():
                for value in values:
                    invalid = await put(2, **{field: value})
                    self.assertEqual(invalid.status_code, 422)
                    self.assertEqual((await self.a.get(APPEARANCE)).json(), latest)
            self.assertEqual((await self.b.get(APPEARANCE)).json(), {"revision": 0, "settings": None})

    return Legacy("test_omitted_fields_and_failed_updates")


def run():
    root = Path.cwd()
    sys.path[:0] = [str(root / "backend"), str(root / "tests")]
    files = {root / "tests" / (n.split(".")[0] + ".py") for n in NAMES}
    paths = {str(path): path.relative_to(root).as_posix() for path in files | {Path(__file__).resolve()}}
    hits = Counter()

    def observe(frame, event, _):
        if event == "return" and frame.f_code.co_name.startswith("assert"):
            caller = frame.f_back
            if caller and (name := paths.get(caller.f_code.co_filename)):
                hits[f"{name}:{caller.f_lineno}"] += 1

    suite = unittest.defaultTestLoader.loadTestsFromNames(NAMES)
    suite.addTest(additional())
    sys.setprofile(observe)
    try:
        with patch("codex_rc.server.services.load_system_loopback_key", return_value=None):
            result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        sys.setprofile(None)
    if not result.wasSuccessful() or result.testsRun != 7 or result.skipped or result.expectedFailures:
        raise SystemExit("Legacy preference checks incomplete")
    print(json.dumps(dict(sorted(hits.items()))))


if __name__ == "__main__":
    run()
