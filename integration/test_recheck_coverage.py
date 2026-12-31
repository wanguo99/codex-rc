"""The 017 reconstruction, supplemental UI probe and upstream records are separate evidence."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import observations
import recheck_coverage as lab
import recheck_coverage_live as live
from verify_matrix import checked


def stream(rows):
    return b"".join(live.PREFIX + json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in rows)


class Recheck(unittest.TestCase):
    def test_missing_keys_and_deleted_status_cannot_be_observations(self):
        with self.assertRaises(ValueError):
            lab.changed({"W": 1}, {"F": 1})
        for status in ("部分验证", "已通过", "转查后继"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                lab.mark(["W", "", status, [], ["stop"], [], [], ["indirect"], ["first"], ["last"]])
        self.assertEqual(
            lab.mark(["W", "", "未测试", [], ["stop"], [], [], ["link"], ["first"], ["last"]]), "IXFL"
        )

    def test_mixed_assertions_are_one_id_with_conflicting_evidence_retained(self):
        b, a = observations.catalogue(), observations.catalogue()
        b["W"]["browser"].update([2, 3])
        a["W"]["assertion"].add(1)
        a["W"]["conditional"].add(2)
        a["W"]["affected"].add(3)
        w, _ = observations.business_tables([], [{"W": "W", "替换终点": "—"}], [], b, a)
        self.assertEqual([lab.mark(row) for row in w], ["SRCL"])

    def test_checked_matrix_has_no_cross_group_credit(self):
        data = checked(lab.OUTPUT / "coverage.json")
        rows = lab.read_rows(lab.OUTPUT / "interactions.tsv")
        self.assertEqual(len(rows), len({r["W"] for r in rows}))
        self.assertEqual(len(rows), data["inventory"]["active"])
        counts = Counter()
        for r in rows:
            mask = "".join(g for g in lab.ORDER if set(r[g]) & set("SRC"))
            counts[mask or "none"] += 1
        self.assertEqual(counts, data["observedGroups"])
        for group, stats in data["observations"].items():
            self.assertEqual(sum(count for mask, count in counts.items() if group in mask), stats["partial"])
            self.assertEqual(stats["S"] + stats["R"] + stats["C"], stats["partial"])
            self.assertEqual(stats["partial"] + stats["absent"], len(rows))
        self.assertEqual(data["observations"]["D"]["partial"], 1739)
        self.assertEqual(data["observations"]["D"]["alsoLatestFailed"], 556)
        self.assertEqual(
            {g: v["damagedH054"] for g, v in data["observedGaps"].items()},
            {"A": 200, "B": 200, "C": 404, "D": 404},
        )
        for proof in data["observedGaps"].values():
            self.assertEqual(proof["emptyModelIds"], {"H065": 1, "H097": 1})

    def test_stale_links_do_not_pass_by_aggregate(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.tsv"
            path.write_text("ID\tline\nW\t2\nW2\t3\n")
            with self.assertRaises(ValueError):
                lab.evidence.compare_table(path, [["W", "3"], ["W2", "2"]])

    def test_live_report_is_web_only_and_matches_probe_and_original_web(self):
        data = checked(lab.OUTPUT / "live.json")
        self.assertRegex(data["attempt"], r"^[0-9a-f]{32}$")
        self.assertEqual(data["mode"], "workspace-fixture")
        self.assertIs(data["serviceStarted"], False)
        self.assertIs(data["passed"], True)
        self.assertEqual(data["steps"], live.STEPS)
        self.assertEqual(data["probe"], lab.digest(live.PROBE))
        # The published run used the exact driver at 80fed829. A later CLI may accept more batches.
        self.assertEqual(data["runner"], "1081a2f77d4f09d2d9f53370632d1b02c85213eb348235aadda152a93153e76f")
        self.assertEqual(data["pins"], lab.evidence.read_pins(lab.evidence.PINS))
        matrix = checked(lab.evidence.ACCEPTANCE / "matrix.json")
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(set(data["groups"]), set("AB"))
        for g, record in data["groups"].items():
            self.assertEqual(record["run"], matrix["groups"][g]["run"])
            self.assertEqual(record["web"], matrix["groups"][g]["frontendSha256"])
            self.assertEqual(set(record["results"]), set(live.ENGINES))
            for engine, receipt in record["results"].items():
                raw = stream(receipt["rows"])
                replay = live.parse(raw, engine, receipt["exit"])
                self.assertEqual(receipt, dict(log=sha256(raw).hexdigest(), **replay))
                self.assertIs(replay["passed"], True)

    def test_new_run_has_its_own_matrix_and_current_driver(self):
        folder = Path(live.ROOT) / "docs/acceptance/018"
        data = checked(folder / "live.json")
        matrix = checked(folder / "matrix.json")
        self.assertIs(data["serviceStarted"], False)
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["runner"], lab.digest(Path(live.__file__)))
        self.assertEqual(data["probe"], lab.digest(live.PROBE))
        self.assertEqual(set(data["groups"]), set("AB"))
        for g, record in data["groups"].items():
            self.assertEqual(record["run"], matrix["groups"][g]["run"])
            self.assertEqual(record["web"], matrix["groups"][g]["frontendSha256"])
            self.assertEqual(set(record["results"]), set(live.ENGINES))
            for engine, receipt in record["results"].items():
                self.assertTrue(live.parse(stream(receipt["rows"]), engine, receipt["exit"])["passed"])

    def test_live_rejects_truncation_timeout_unknown_fields_and_missing_control(self):
        rows = checked(lab.OUTPUT / "live.json")["groups"]["A"]["results"]["chromium"]["rows"]
        for code, records in [(0, rows[:1]), (124, rows), (1, rows)]:
            self.assertFalse(live.parse(stream(records), "chromium", code)["passed"])
        for delta in (
            dict(view="touch"),
            dict(engine="firefox"),
            dict(version=""),
            dict(pageErrors=1),
            dict(checks=live.STEPS[:-1]),
            dict(private="content"),
        ):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                live.parse(stream([rows[0] | delta, rows[1]]), "chromium", 0)

    def test_startup_failure_records_all_unrun(self):
        with TemporaryDirectory() as root:
            work = Path(root) / "lab"
            with patch.object(live, "context", side_effect=ValueError("private")):
                with self.assertRaises(ValueError):
                    live.execute(Path(root) / "matrix", Path(root) / "browsers", work)
            self.assertEqual(checked(work / "run.json")["state"], "failed")
            lines = (work / "attempts.jsonl").read_text().splitlines()
            self.assertEqual(Counter(json.loads(line)["state"] for line in lines), {"not-run": 12})
            self.assertNotIn("private", (work / "run.json").read_text())


if __name__ == "__main__":
    unittest.main()
