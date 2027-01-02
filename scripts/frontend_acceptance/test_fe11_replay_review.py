"""Offline replay evidence checks. No services or browser processes."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fe11_replay_review import compare, oracles, references, summary
from pair_evidence import ENGINES, Scenario, resources


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        dist = root / "frontend/dist"
        dist.mkdir(parents=True)
        (dist / "index.html").write_text("index")
        (dist / "sw.js").write_text("worker")
        self.assets = resources(dist)
        source = "scripts/frontend_acceptance/connection_pair.mjs"
        (root / source).parent.mkdir(parents=True)
        (root / source).write_text("\ncheck('W06-021', true, 'fixture')\n")
        self.case = Scenario("connection_pair", "python")
        self.check = {"id": "W06-021", "check": source + ":2", "scope": "fixture"}
        self.old = [{"limits": ["fixture"], "checks": [{**self.check, "scope": "earlier"}]}]
        self.latest = [{"limits": ["fixture"], "checks": [self.check]}]
        self.history = {
            (self.case, engine): [("old:2", self.old), ("new:3", self.latest)] for engine in ENGINES
        }

    def run_files(self, label, reports, status="pass", **fields):
        folder = self.root / ".local" / label
        folder.mkdir(parents=True, exist_ok=True)
        runs = []
        for engine in ENGINES:
            name = self.case.name + "-" + engine
            runs.append(dict(name=name, status=status))
            data = dict(self.assets, backend="python", engine=engine, browserVersion="1")
            (folder / (name + ".jsonl")).write_text(
                "".join(json.dumps({**data, **r, **fields}) + "\n" for r in reports)
            )
        (folder / "results.jsonl").write_text("".join(json.dumps(row) + "\n" for row in runs))
        return folder

    def test_archived_duplicates(self):
        history = references()
        differences = [c.entry for (c, _), records in history.items() if len(oracles(records)) > 1]
        self.assertEqual(len(history), 4839)
        self.assertEqual(differences, ["connection_pair"] * 12)

    def test_failed_prefix_and_earlier_oracle_are_not_current_passes(self):
        a = self.run_files("A", self.old, "ValueError")
        b = self.run_files("B", self.latest)
        rows, assets = compare(self.history, {"A": a, "B": b}, sources=True)
        totals = summary(rows, assets)
        self.assertEqual(totals["AB"], {"failed/pass": 3})
        self.assertEqual(totals["A"]["observedW"], 0)
        self.assertEqual(totals["B"]["sameInputThreeEnginesW"], 1)
        self.assertEqual(totals["B"]["everyExpectedRunW"], 1)
        for row in rows:
            self.assertEqual(row["references"], [["new:3"], ["old:2"]])
            self.assertEqual([diff[0]["scope"] for diff in row["oracleDifferences"]], ["fixture", "earlier"])
            self.assertEqual(row["A"]["failure"], "earlier-oracle")
            self.assertEqual(row["B"]["observations"][0]["check"], self.check["check"])
        self.run_files("A", self.latest, "ValueError", failed="W06-021", kind="timeout")
        rows, assets = compare(self.history, {"A": a})
        self.assertEqual(summary(rows, assets)["A"]["failures"], {"timeout": 3})
        self.assertNotIn("w", rows[0]["A"])

    def test_pass_marker_does_not_override_raw_evidence(self):
        wrong_line = {**self.check, "check": self.check["check"].replace(":2", ":1")}
        for reports, extra in (
            (self.old, {}),
            (self.latest, {"manifestSha256": "other"}),
            (self.latest, {"backend": "rust"}),
            (self.latest, {"failed": "W06-021"}),
            ([{"checks": [wrong_line], "limits": ["fixture"]}], {}),
        ):
            folder = self.run_files("A", reports, **extra)
            with self.assertRaises(ValueError):
                compare(self.history, {"A": folder})

    def test_partial_progress_never_implies_another_engine(self):
        folder = self.run_files("B", self.latest)
        result = folder / "results.jsonl"
        line = result.read_text().splitlines()[0] + "\n"
        result.write_text(line + "{")
        rows, assets = compare(self.history, {"B": folder}, partial=True)
        totals = summary(rows, assets)["B"]
        self.assertEqual(totals["jobs"], {"pass": 1, "pending": 2})
        self.assertEqual(totals["observedW"], 1)
        self.assertEqual(totals["sameInputThreeEnginesW"], 0)
        self.assertEqual(totals["everyExpectedRunW"], 0)
        for content in (line, line * 2):
            result.write_text(content)
            with self.assertRaises(ValueError):
                compare(self.history, {"B": folder})


if __name__ == "__main__":
    unittest.main()
