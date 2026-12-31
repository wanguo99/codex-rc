"""Cross-check the exported attempt ledger against immutable 017 sources."""

from collections import Counter
import json
import unittest

from batch import ROOT, read_pins
import replay_evidence as proof

HERE = ROOT / "docs/acceptance/recheck"


class EvidenceTests(unittest.TestCase):
    def test_no_free_text_or_log_capture(self):
        data = proof.safe({"log": "private", "message": "private", "nodeExit": 1, "clues": ["timeout"]})
        self.assertEqual(data, {"nodeExit": 1, "clues": ["timeout"]})
        for bad in [
            {"clues": ["private"]},
            {"exit": "private"},
            {"failure": "https://example.invalid"},
            {"nodeOutput": 1},
        ]:
            with self.assertRaises(ValueError):
                proof.safe(bad)

    def test_private_sources_and_completeness(self):
        matrix = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_text())
        counts = Counter()
        for label in ("inputs", "attachments"):
            runs = json.loads((HERE / label / "runs.json").read_text())
            self.assertEqual(runs["pins"], read_pins(ROOT / "integration/batches/017.json"))
            self.assertEqual(runs["batch"], matrix["batch"])
            for g in runs["groups"]:
                self.assertEqual(runs["groups"][g], {k: matrix["groups"][g][k] for k in proof.PROOF})
            seen = set()
            advertised = {v["attempt"]: v["count"] for v in runs["attempts"].values()}
            consumed = Counter()
            for row in map(json.loads, (HERE / label / "paired.jsonl").read_text().splitlines()):
                key = tuple(row[k] for k in ("attempt", *proof.replay.FIELDS))
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertIn(row["state"], proof.STATES)
                consumed[key[0]] += 1
                counts[row["state"]] += 1
                if row["state"] == "passed":
                    self.assertTrue(row["checks"])
                    self.assertEqual(row["exit"], 0)
                if row["state"] == "not-run":
                    self.assertNotIn("exit", row)
            self.assertEqual(consumed, advertised)
        self.assertEqual(
            counts, {"passed": 93, "failed": 11, "not-run": 8, "timeout": 2, "extra-check-failed": 4}
        )

    def test_observer_boundaries(self):
        matrix = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_text())
        for doc, n in (
            ("terminal", 8),
            ("attachment-switch", 16),
            ("service", 17),
            ("rollback", 24),
            ("reading", 4),
            ("python", 1),
            ("shutdown", 2),
        ):
            rows = list(map(json.loads, (HERE / (doc + ".jsonl")).read_text().splitlines()))
            self.assertEqual(len(rows), n)
            for row in rows:
                self.assertEqual(row["batch"], matrix["batch"])
                if "group" in row:
                    self.assertEqual(row["run"], matrix["groups"][row["group"]]["run"])
                if doc == "rollback":
                    self.assertEqual(row["passed"], row["group"] in "AB")
                    self.assertEqual(row["connection"]["replays"], int(row["passed"]))
                    self.assertTrue(row["authorityUnchanged"])
                if doc == "terminal" and row["mode"] == "webkit":
                    self.assertEqual(row["error"], "socket-error")
                if doc == "attachment-switch" and row["mode"] == "measure-relay":
                    self.assertTrue(row["storage"]["exact"])
                    self.assertEqual(row["storage"]["secondFiles"], 0)
                    self.assertEqual(row["transport"]["status"], 201)
