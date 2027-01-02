"""The replay distinguishes an observed retry from a failure before instrumentation."""

import json
import unittest
from unittest.mock import patch

import menu_assets as menu


def log(fail=()):
    rows = []
    for i, name in enumerate(menu.SLOTS, 1):
        title = "W23-008" if name == "SshTerminal" else name
        rows.append(("not ok" if i in fail else "ok") + f" {i} - {title} case")
        rows.append("# " + json.dumps(dict(name=name, scripts=2 if i in fail else 1, preloaded=i in fail)))
    return "\n".join(
        [
            *rows,
            "# tests 14",
            f"# pass {14 - len(fail)}",
            f"# fail {len(fail)}",
            "# cancelled 0",
            "# skipped 0",
            "# todo 0",
        ]
    )


class Menu(unittest.TestCase):
    def test_both_conditions(self):
        self.assertEqual(menu.parse(log(), 0)["counts"]["pass"], 14)
        rows = menu.parse(log((11, 12, 13, 14)), 1)
        self.assertEqual(rows["counts"]["failedTests"], [11, 12, 13, 14])
        self.assertEqual(rows["cases"]["SshTerminal"], dict(passed=False, preloaded=True, scripts=2))

    def test_early_failure_unknown(self):
        text = log((1,)).splitlines()
        del text[1]
        self.assertEqual(menu.parse("\n".join(text), 1)["cases"]["SessionManagement"], dict(passed=False))

    def test_changed_evidence(self):
        raw = log()
        for old, new in (
            ("ok 2 -", "ok 1 -"),
            ("ok 4 -", "ok 6 -"),
            ('"scripts": 1', '"scripts": 2'),
            ('"scripts": 1', '"scripts": true'),
            ('"preloaded": false', '"preloaded": 0'),
            ("# tests 14", "# tests 13"),
            ("# pass 14", "# pass 13"),
            ("W23-008", "other"),
            ("HistorySearchPanel", "ManagementPanel"),
        ):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                menu.parse(raw.replace(old, new), 0)

    def test_status(self):
        for text, status in (
            (log(), 1),
            (log((6,)), 0),
            (log(), False),
            (log(), 137),
            (log() + "\n" + log(), 0),
        ):
            with self.subTest(status=status), self.assertRaises(ValueError):
                menu.parse(text, status)

    def test_missing_or_duplicate(self):
        rows = log().splitlines()
        for changed in (rows[1:], rows[:1] + rows[2:], rows + [rows[1]]):
            with self.assertRaises(ValueError):
                menu.parse("\n".join(changed), 0)

    def test_reference(self):
        pins = {k: {menu.FE: k, menu.BE: "same", "main": "main"} for k in menu.BATCH}
        for change in ("main", menu.BE):
            with self.assertRaises(ValueError):
                menu.compare({**pins, "008": {**pins["008"], change: "other"}})
        with patch.object(menu, "git", side_effect=[b"008", b"other"]):
            with self.assertRaises(ValueError):
                menu.compare(pins)
