"""Protect the distinction between historical hits, observed focus and a paired settings receipt."""

import json
from pathlib import Path
import unittest

import supplement_018_focus as focus
import supplement_018_focus_save as save


class FocusEvidence(unittest.TestCase):
    def test_original_rail_expectations_survive_instrumentation(self):
        commit = focus.read_pins(focus.ROOT / "integration/batches/010.json")[focus.FE]
        original = focus.git(focus.ROOT, "show", f"{commit}:rust-frontend/tests/{focus.RAIL}").decode()
        patched = focus.instrument(original)
        self.assertEqual(patched.splitlines()[167].strip(), "assert.deepEqual(lost, [])")
        self.assertIn("const original = await launch.elementHandle()", patched)
        with self.assertRaises(ValueError):
            focus.instrument(patched)

    def test_retained_receipt_cannot_hide_keyboard_failure(self):
        path = Path(focus.ROOT, "docs/acceptance/018/focus.jsonl")
        header, *rows = map(json.loads, path.read_bytes().splitlines())
        self.assertEqual(header["setup"]["state"], "not-run")
        self.assertEqual(len(rows), 10)
        for row in rows[:3]:
            self.assertEqual(row["exit"], 1)
            detail = row["detail"]
            self.assertEqual(len(detail["lost"]), 15)
            self.assertEqual(
                {k for k in detail["lost"] if detail["observations"][k]["targetActive"]},
                {"W03-128.short"},
            )
            self.assertTrue(detail["observations"]["W24-206"]["restored"])
            self.assertFalse(detail["observations"]["W24-192"]["restored"])
        self.assertEqual(rows[3]["detail"]["failure"], "zoom-save-focus")
        for row in rows[4:]:
            log = "FOCUS " + json.dumps(row["detail"])
            observed = save.analyze(row["job"], "chromium", log, row["exit"])
            self.assertTrue(observed["paired"])
            if row["exit"]:
                self.assertTrue(observed["saved"] and observed["body"])
                with self.assertRaises(ValueError):
                    save.analyze(row["job"], "chromium", log, 0)
            else:
                for wrong in ({"writes": 2}, {"kept": False}, {"paired": False}, {"receipt": 0}):
                    with self.assertRaises(ValueError):
                        save.analyze(
                            row["job"], "chromium", "FOCUS " + json.dumps(dict(observed, **wrong)), 0
                        )
