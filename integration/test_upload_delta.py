"""Offline integrity and negative checks for the 010 evidence handoff."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import BE, FE, INT
from feature_delta_sources import content
import upload_delta as delta
import upload_delta_evidence as evidence
from upload_delta_scope import UPLOAD_W, upload_ids
import upload_delta_sources as sources


class ReadTests(unittest.TestCase):
    def test_lock_all_four_pins(self):
        after = sources.pinned()["010"]
        for key in (FE, BE, INT, "main"):
            with patch.object(sources, "read_pins", return_value=after | {key: "0" * 40}):
                with self.assertRaises(ValueError):
                    sources.pinned()

    def test_only_append_results_and_issues(self):
        before = '{"n":1}\n'
        after = before + '{"n":2}\n'
        self.assertEqual(evidence.appended(before, after, [2]), {2: {"n": 2}})
        for changed in (after.replace("1", "3"), after[:-1], before, after + before):
            with self.assertRaises(ValueError):
                evidence.appended(before, changed, [2])

    def test_updates_preserve_earlier_status_and_order(self):
        prior = {"id": "A", "updates": [1, 2]}
        self.assertEqual(evidence.updates(prior, prior | {"updates": [1, 2, 3]}), [3])
        for change in ({"id": "B"}, {"updates": [2, 1, 3]}, {"updates": [1]}):
            with self.assertRaises(ValueError):
                evidence.updates(prior, prior | change)

    def test_reference_checks_real_observation_not_just_w(self):
        record = json.loads(content(sources.HEAD, sources.RESULTS).splitlines()[1018])
        ledger = json.loads(content(sources.HEAD, sources.LEDGER).splitlines()[3016])
        update = ledger["updates"][-1]

        def verify(row):
            return evidence.reference(ledger["id"], ledger["features"], update, {1019: row})

        self.assertEqual(verify(record), 1019)
        for change in ({"group": "A"}, {"id": "W16-192"}, {"remaining": ""}, {"commit": sources.HEAD}):
            with self.assertRaises(ValueError):
                verify(record | change)

    def test_scope_and_citation_must_match_sources(self):
        with self.assertRaises(ValueError):
            upload_ids("对应 W16-160、162。")
        for ref in ("file:3-1", "file:1-3", "file:0", "file"):
            with patch.object(evidence, "content", return_value="a\nb\n"):
                with self.assertRaises(ValueError):
                    evidence.citations(sources.HEAD, [ref])


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta, cls.rows = delta.collect()

    def test_counts_and_digests(self):
        self.assertFalse(self.meta["runtime"])
        book = self.meta["ledger"]
        self.assertEqual((book["features"], book["active"], book["retired"]), (1442, 7152, 6))
        self.assertEqual((book["operations"], book["http"], book["messages"]), (140, 114, 66))
        diffs = {k for k, v in book["afterSha256"].items() if v != book["originalSha256"][k]}
        self.assertEqual(diffs, {"interactions.tsv"})
        self.assertEqual(book["before"], {"已验证通过": 4150, "部分验证": 3002})
        self.assertEqual(book["after"], {"已验证通过": 4148, "部分验证": 3004})
        self.assertEqual(self.meta["statusChanges"], ["W12-019", "W23-369"])

    def test_scope_and_overlaps(self):
        rows = {r[0]: r for r in self.rows["scope"]}
        self.assertEqual(len(rows), 156)
        self.assertEqual(sum(r[3] == "来源点名" for r in rows.values()), 77)
        self.assertEqual({k for k, r in rows.items() if "上传说明点名" in r[4]}, UPLOAD_W)
        self.assertEqual({k for k, r in rows.items() if "源码变更行" in r[4]}, {"W16-178", "W16-192"})
        self.assertIsNone(rows["W16-192"][5])
        self.assertNotIn("H101", rows["W16-179"][8])
        self.assertIn("H101", rows["W16-191"][9])
        self.assertEqual(rows["W23-106"][3], "保守复验")
        self.assertEqual(len(self.meta["scope"]["previousExactF"]["terminal"]), 9)
        counts = self.meta["scope"]["counts"]
        self.assertEqual((counts["uploadScope"], counts["historyIntersection"]), (79, 6))

    def test_upstream_does_not_close_p0(self):
        reports = self.meta["sourceRecords"]["reports"]
        self.assertEqual(set(reports), {"INT-054", "INT-055"})
        for number, issue, fix in (("INT-054", "FE13-I079", [sources.FIX]), ("INT-055", "FE13-I080", [])):
            row = reports[number]
            self.assertEqual((row["issue"], row["upstreamChanges"]), (issue, fix))
            self.assertTrue(row["reservedOnly"])
            self.assertIsNone(row["independentResult"])
            self.assertEqual(row["blockerReported"], issue == "FE13-I080")
        self.assertEqual(
            {name for name, place in self.meta["contract"]["H101"]["required"] if place == "query"},
            {"connectionEpoch"},
        )

    def test_old_terminal_and_lazy_runs_are_not_matrix_results(self):
        self.assertEqual(self.meta["observationsByGroup"], {"A": 10, "B": 12, "rust-mock": 12})
        self.assertEqual(self.meta["ledgerEffect"], {"原版对照": 10, "中间追加": 2, "最新追加": 22})
        touched = {r[0]: r[-1] for r in self.rows["changes"]}
        self.assertEqual(touched["W23-369"], ["1000", "1002"])
        self.assertEqual(touched["W23-008"], ["1009", "1013"])
        for row in self.rows["observations"]:
            self.assertEqual(row[7], "部分验证")
            self.assertEqual(row[8] == "原版对照", row[3] == "A")
            if row[1] in UPLOAD_W:
                self.assertEqual(row[3:7], ["rust-mock", sources.FIX, None, None])

    def test_tables_are_reproducible_without_overwriting(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "new"
            delta.publish(root, self.meta, self.rows)
            with self.assertRaises(FileExistsError):
                delta.publish(root, self.meta, self.rows)
            document = json.loads((root / "upload-delta.json").read_text())
            self.assertEqual(len(document["tables"]), 5)
            for path, stats in document["tables"].items():
                raw = (root / path).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), stats["sha256"])
                self.assertEqual(raw.count(b"\n"), stats["rows"] + 1)


if __name__ == "__main__":
    unittest.main()
