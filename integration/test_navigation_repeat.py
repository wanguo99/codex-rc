import json
from pathlib import Path
import unittest

from navigation_repeat import payload


class Navigation(unittest.TestCase):
    def test_only_one_failed_report(self):
        raw = b'{"failed":"login"}\nTraceback (most recent call last):\n...\nAssertionError: python runtime pair failed\n'
        self.assertEqual(payload(raw), raw.splitlines()[0])
        for changed in [raw + raw, raw.splitlines()[0], raw + b"other", b"text\n" + raw]:
            with self.assertRaises(ValueError):
                payload(changed)

    def test_failures_preserved(self):
        path = Path(__file__).resolve().parents[1] / "docs/acceptance/011/navigation.json"
        first, replay = json.loads(path.read_bytes())["attempts"]

        def key(r):
            return r["case"], r["engine"], r["view"]

        self.assertEqual(len({key(r) for r in first}), 108)
        self.assertCountEqual([key(r) for r in first if not r["passed"]], [key(r) for r in replay])
        self.assertEqual(len(replay), 7)
        self.assertEqual([key(r) for r in replay if r["passed"]], [("binding-config", "chromium", "touch")])
        for group in [first, replay]:
            wrong = [r for r in group if r["case"] == "upload-late-overflow"]
            self.assertEqual(len(wrong), 6)
            for row in wrong:
                self.assertEqual((row["passed"], row["exit"], row["failure"]), (False, 1, "FE13.upload.late"))
                self.assertEqual(row["files"], dict(original=0, replacement=1, complete=1, extra=0, turns=0))
