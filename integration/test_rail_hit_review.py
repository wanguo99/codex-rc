"""Reject drift in the rail diagnostics, missing centers and inconsistent results."""

import json
import unittest
from hashlib import sha256

from batch import FE, ROOT, git, read_pins
from rail_hit_results import point, parse, driver, focus


class RailTests(unittest.TestCase):
    def test_same_probe(self):
        data = json.loads((ROOT / "docs/acceptance/023/rail-hit.json").read_text())
        for batch in ("018", "019"):
            pins = read_pins(ROOT / f"integration/batches/{batch}.json")
            raw = git(ROOT, "show", f"{pins[FE]}:rust-frontend/tests/{focus.RAIL}").decode()
            script = driver.instrument(raw)
            self.assertIn("assert.deepEqual(lost", script.splitlines()[181])
            self.assertRaises(ValueError, driver.instrument, script)
            proof = json.loads((ROOT / f"docs/acceptance/{batch}/matrix.json").read_text())
            cases = data[batch]["cases"]
            self.assertEqual(data[batch]["batch"], proof["batch"])
            self.assertEqual(data[batch]["web"], proof["groups"]["A"]["frontendSha256"])
            self.assertEqual([c["exit"] for c in cases], [1] * 3 + ([0] * 6 if batch == "019" else []))
            self.assertEqual([c["engine"] for c in cases[:3]], list(focus.ENGINES))
            for row in cases[:3]:
                self.assertEqual(row["run"], proof["groups"]["A"]["run"])
                self.assertEqual(row["script"], sha256(script.encode()).hexdigest())
                self.assertEqual(row["result"]["count"], 25)
                for sample in row["result"]["points"]:
                    point(sample, {"targetActive": sample["id"] == "W03-128.short"})

    def test_invalid_points(self):
        data = json.loads((ROOT / "docs/acceptance/023/rail-hit.json").read_text())
        sample = data["018"]["cases"][0]["result"]["points"][1]
        for change in (
            dict(rect=[1, 1, 2, 2]),
            dict(inside=True),
            dict(hit=True),
            dict(focused=True),
            dict(active=False),
            dict(extra="redact"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                point(sample | change, {"targetActive": True})

    def test_reject_early_exit(self):
        for code in (0, 1, 2):
            self.assertRaises(ValueError, parse, "chromium", "", code)
