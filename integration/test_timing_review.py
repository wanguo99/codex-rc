"""Diagnostic counts are supplemental and cannot silently replace failed initial runs."""

import unittest
import json

from batch import ROOT, BE, git
import timing_review as review


class Timing(unittest.TestCase):
    def test_each_probe_and_observation(self):
        from hashlib import sha256

        for number in ("008", "009"):
            pins, matrix = review.reviewed(number)
            book = ROOT / "docs/acceptance" / number
            rows = json.loads((book / "timing.json").read_bytes())
            expected = {"timing": 2 if number == "008" else 4, "hit": 1, "body": 1, "clear": 1, "stable": 1}
            seen = set()
            for row in rows:
                self.assertEqual(row["run"], matrix["groups"]["D"]["run"])
                self.assertEqual(row["batch"], matrix["batch"])
                # Successful captures can print identical summaries across distinct trials.
                key = (row["probe"], row["log"], row["sequence"])
                self.assertNotIn(key, seen)
                seen.add(key)
                case = row["case"]
                file, sha = review.SCRIPTS[case]
                raw = git(ROOT, "show", pins[BE] + ":scripts/" + file)
                mode = row["mode"]
                src = review.observe(case, raw, *review.MODES[mode])
                self.assertEqual(sha256(src.encode()).hexdigest(), row["probe"])
                self.assertEqual(sha, row["original"])
                self.assertEqual(src.count("setDefaultTimeout("), raw.count(b"setDefaultTimeout("))
                self.assertGreaterEqual(src.count("assert."), raw.count(b"assert."))
                expected[mode] -= 1
            self.assertFalse(any(expected.values()))

    def test_mixed_scope(self):
        pins, _ = review.reviewed("009")
        raw = git(ROOT, "show", pins[BE] + ":scripts/" + review.SCRIPTS["chat_controls"][0])
        for bad in [(False, True), (True, False, True), (True, True, False, True)]:
            with self.assertRaises(ValueError):
                review.observe("chat_controls", raw, *bad)

    def test_pinned_scripts(self):
        for n in ("008", "009"):
            pins, _ = review.reviewed(n)
            for case, (name, _) in review.SCRIPTS.items():
                src = git(ROOT, "show", pins[BE] + ":scripts/" + name)
                probe = review.observe(case, src)
                self.assertEqual(probe.count("setDefaultTimeout("), src.count(b"setDefaultTimeout("))
                self.assertEqual(probe.count("assert."), src.count(b"assert."))
                with self.assertRaises(ValueError):
                    review.observe(case, src + b"\n")

    def test_phases(self):
        prefix = "PASS Python Chromium delivery\n"
        for s in ("response", "failed", "fulfilled", "timeout"):
            data = dict(response=0, failed=0, fulfilled=0, timeout=0)
            data[s] = 1
            result = review.evidence("late", prefix + "late switch timing " + json.dumps(data), 1)
            self.assertEqual(result["counts"], data)
            self.assertEqual(result["complete"], 1)
        self.assertTrue(review.evidence("late", prefix, 1)["otherFailure"])
        self.assertEqual(review.evidence("late", prefix + "PASS Rust Chromium delivery", 0)["complete"], 2)
        with self.assertRaises(ValueError):
            review.evidence("late", prefix, 0)
        with self.assertRaises(ValueError):
            review.evidence("late", "PASS Rust Chromium delivery", 1)

    def test_touch(self):
        data = dict(start=1, move=5, end=1, cancel=0, swipe=2, plans=1, menus=0)
        prefix = "PASS Python controls\nPASS Rust controls\nmenu to plan and back to the same menu timing "
        r = review.evidence("chat_controls", prefix + json.dumps(data), 1)
        self.assertEqual(r["counts"], data)
        self.assertEqual(r["complete"], 2)
        for bad in ({"text": "x"}, {**data, "other": 0}, {**data, "plans": True}, {**data, "end": -1}):
            with self.assertRaises(ValueError):
                review.evidence("chat_controls", prefix + json.dumps(bad), 1)
