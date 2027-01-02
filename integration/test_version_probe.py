"""Check the isolated update fixture receipts without launching a browser."""

from collections import Counter
import csv
import json
from pathlib import Path
import unittest

from version_probe import BASE_CASES, BATCH, BOUNDARIES, CALLS, ROOT, digest, parse

REPORTS = ROOT / "docs/comparison/001/versions/extra"
# The original ten cases used the driver committed in 54227053.
INITIAL = {
    "mjs": "0be5bbd0df814aee8da0829649a948982fa093469937d0a144253f00df0bc979",
    "py": "d3e5ffce513b0942efaf326933edd98433592ecf5a95090d607c42afcbcb6b96",
}


def proof(name, calls, saved=None, line=None, **extra):
    record = dict(name=name, calls=calls, oldSuccess=saved, line=line, **extra)
    return b"PROBE " + json.dumps(record).encode() + b"\n"


class VersionProbeTests(unittest.TestCase):
    def test_rejects_unexpected_or_private_fields(self):
        good = proof("failed", CALLS["failed"])
        for data in (
            good + good,
            b"",
            proof("other", "R"),
            proof("failed", "bad"),
            proof("failed", "RI", raw="unused"),
            proof("failed", "RI", line=True),
            proof("failed", "RI", saved=False),
        ):
            with self.assertRaises((ValueError, TypeError)):
                parse("A", "failed", 0, data)

    def test_duplicated_write_and_interruption_never_pass(self):
        for code, data in (
            (0, proof("failed", "RIIRRR")),
            (1, proof("failed", CALLS["failed"])),
            (0, proof("failed", CALLS["failed"], line=30)),
            (1, b""),
        ):
            self.assertFalse(parse("B", "failed", code, data)["passed"])

    def test_previous_success_is_not_a_generic_pass_condition(self):
        for group in ("A", "B"):
            for saved in (False, True):
                record = parse(group, "policy", 0, proof("policy", CALLS["policy"], saved))
                self.assertEqual(record["passed"], saved == (group == "A"))

    def test_blocked_writes_and_automatic_retries_are_not_normalized(self):
        for case, calls in (
            ("blocked-save", "RS"),
            ("blocked-actions", "RI"),
            ("blocked-actions", "RC"),
            ("late-read", "RIRRR"),
            ("late-check", "RCCR"),
            ("late-install", "RIIR"),
            ("late-save", "RSS"),
        ):
            self.assertFalse(parse("A", case, 0, proof(case, calls))["passed"])

    def test_frozen_cases_and_failed_pilot_stay_separate(self):
        matrix = json.loads((ROOT / "docs/acceptance/001/matrix.json").read_bytes())
        pilot = json.loads((REPORTS / "pilot-01.json").read_bytes())
        first = pilot["groups"]["A"]["cases"]
        self.assertEqual(first, [dict(name="checks", calls="R", line=441, passed=False, oldSuccess=None)])
        seen = Counter()
        for name in ("A-checks", "A-other", "B", "A-limits", "B-limits"):
            report = json.loads((REPORTS / f"{name}.json").read_bytes())
            limits = name.endswith("-limits")
            self.assertEqual(report["batch"], BATCH)
            self.assertEqual(report["engine"], "chromium")
            self.assertEqual(report["main"], matrix["branches"]["main"]["commit"])
            self.assertEqual(report["fixtures"], pilot["fixtures"])
            for kind, ext in (("probe", "mjs"), ("runner", "py")):
                expected = (
                    digest(Path(__file__).with_name("version_probe." + ext)) if limits else INITIAL[ext]
                )
                self.assertEqual(report[kind + "Sha256"], expected)
            for group, data in report["groups"].items():
                self.assertEqual(group, name[0])
                self.assertEqual(data["playwright"], "1.65.0")
                self.assertEqual(data["run"], matrix["groups"][group]["run"])
                self.assertEqual(data["webSha256"], matrix["groups"][group]["frontendSha256"])
                for item in data["cases"]:
                    case = item["name"]
                    self.assertIn(case, BOUNDARIES if limits else BASE_CASES)
                    outcome = parse(
                        group, case, 0, proof(case, item["calls"], item["oldSuccess"], item["line"])
                    )
                    self.assertTrue(outcome["passed"])
                    self.assertEqual(item, outcome)
                    seen[group, case] += 1
        self.assertEqual(seen, Counter((group, case) for group in "AB" for case in CALLS))

    def test_only_original_service_gaps_receive_supplementary_page_links(self):
        with (REPORTS.parent / "interactions.tsv").open(encoding="utf-8") as rows:
            expected = [row["W"] for row in csv.DictReader(rows, delimiter="\t") if row["证据层级"] == "缺口"]
        self.assertEqual(len(expected), 26)
        with (REPORTS / "gap-links.tsv").open(encoding="utf-8") as table:
            links = list(csv.DictReader(table, delimiter="\t"))
        self.assertEqual([row["W"] for row in links], expected)
        lines = Path(__file__).with_name("version_probe.mjs").read_text(encoding="utf-8").splitlines()
        for row in links:
            self.assertTrue(set(row["场景"].split("|")) <= CALLS.keys())
            first, last = map(int, row["浏览器驱动行"].split("-"))
            self.assertTrue(1 <= first <= last <= len(lines))
            self.assertTrue(row["页面证据"] and row["仍需区分"])


if __name__ == "__main__":
    unittest.main()
