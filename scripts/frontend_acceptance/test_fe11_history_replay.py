"""Negative controls for a title-scoped replay. No browser or archived run needed."""

import unittest
from unittest.mock import patch

import fe11_history_replay as replay
from fe11_history_replay import ordered, required_logs, tap

SAMPLE = """TAP version 13
# Subtest: initial
ok 1 - initial
# Subtest: blocked
not ok 2 - blocked
  location: (tests/sample.mjs:34:1)
1..2
# tests 2
# suites 0
# pass 1
# fail 1
# cancelled 0
# skipped 0
# todo 0
"""
RED = {"blocked": "sample.mjs:34"}


class TitleReplay(unittest.TestCase):
    def test_row_replay_requires_original_paint_failure(self):
        for name, location in replay.ROW_RED.items():
            code = "W08-130" if name.startswith("desktop ") else "W08-132"
            sample = (
                SAMPLE.replace("blocked", name)
                .replace("tests/sample.mjs:34", "fixture/" + location)
                .replace("1..2", f"    {code}\n    inset\n  code: 'ERR_ASSERTION'\n1..2")
            )
            expected = {name: location}
            self.assertEqual(tap(sample, expected), ["initial", name])
            for marker in (code, "inset", "ERR_ASSERTION", ":143"):
                with self.subTest(marker=marker), self.assertRaises(ValueError):
                    tap(sample.replace(marker, "other"), expected)

    def test_wrong_failure_at_plan_line_rejected(self):
        self.assertEqual(set(replay.PLAN_FAILURES), set(replay.RED.values()))
        for name, location in replay.RED.items():
            markers = replay.PLAN_FAILURES[location]
            sample = (
                SAMPLE.replace("blocked", name)
                .replace("tests/sample.mjs:34", "fixture/" + location)
                .replace("1..2", "\n".join((*markers, "1..2")))
            )
            self.assertEqual(tap(sample, {name: location}), ["initial", name])
            for marker in markers:
                with self.subTest(marker=marker), self.assertRaises(ValueError):
                    tap(sample.replace(marker, "other"), {name: location})

    def test_condition_drivers_are_exact_for_each_scope(self):
        files = ["early-organization.test.mjs", "proof-early-organization.test.mjs"]
        self.assertEqual(ordered(files), replay.ROW_FILES)
        meta = {"files": files, "probes": ["tests/startup.test.mjs"]}
        self.assertNotIn("conditions.jsonl", required_logs(meta))
        with self.assertRaises(ValueError):
            required_logs({**meta, "probes": ["tests/" + files[0]]})
        with self.assertRaises(ValueError):
            required_logs({**meta, "files": files[::-1]})
        probes = sorted(replay.PLAN_PROBES)
        files = [path.removeprefix("tests/") for path in probes]
        with patch.object(replay, "FILES", ordered(files)):
            self.assertIn("conditions.jsonl", required_logs({"files": files, "probes": probes}))
            with self.assertRaises(ValueError):
                required_logs({"files": files, "probes": probes[1:]})

    def test_exact_titles_and_location(self):
        self.assertEqual(tap(SAMPLE, RED), ["initial", "blocked"])
        self.assertNotEqual(ordered(["a", "b"]), ordered(["b", "a"]))

    def test_changed_result_is_not_a_replay(self):
        for needle, changed in (
            ("# skipped 0", "# skipped 1"),
            ("# cancelled 0", "# cancelled 1"),
            ("# todo 0", "# todo 1"),
            ("# pass 1", "# pass 0"),
            ("ok 1 - initial", "ok 1 - amended"),
            ("not ok 2 - blocked", "ok 2 - blocked"),
            ("sample.mjs:34", "sample.mjs:33"),
            ("sample.mjs:34", "sample.mjs:340"),
        ):
            with self.subTest(change=changed), self.assertRaises(ValueError):
                tap(SAMPLE.replace(needle, changed), RED)
        with self.assertRaises(ValueError):
            tap(SAMPLE.replace("blocked", "initial"), {"initial": "sample.mjs:34"})
        with self.assertRaises(ValueError):
            tap("1..0\n", {})


if __name__ == "__main__":
    unittest.main()
