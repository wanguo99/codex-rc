"""Check the isolated update fixture receipts without launching a browser."""

from collections import Counter
import json
from pathlib import Path
import unittest

from version_probe import BATCH, CALLS, ROOT, digest, parse

REPORTS = ROOT / "docs/comparison/001/versions/extra"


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

    def test_frozen_cases_and_failed_pilot_stay_separate(self):
        matrix = json.loads((ROOT / "docs/acceptance/001/matrix.json").read_bytes())
        pilot = json.loads((REPORTS / "pilot-01.json").read_bytes())
        first = pilot["groups"]["A"]["cases"]
        self.assertEqual(first, [dict(name="checks", calls="R", line=441, passed=False, oldSuccess=None)])
        seen = Counter()
        for name in ("A-checks", "A-other", "B"):
            report = json.loads((REPORTS / f"{name}.json").read_bytes())
            self.assertEqual(report["batch"], BATCH)
            self.assertEqual(report["main"], matrix["branches"]["main"]["commit"])
            self.assertEqual(report["fixtures"], pilot["fixtures"])
            for kind, ext in (("probe", "mjs"), ("runner", "py")):
                self.assertEqual(
                    report[kind + "Sha256"], digest(Path(__file__).with_name("version_probe." + ext))
                )
            for group, data in report["groups"].items():
                self.assertEqual(group, name[0])
                self.assertEqual(data["run"], matrix["groups"][group]["run"])
                self.assertEqual(data["webSha256"], matrix["groups"][group]["frontendSha256"])
                for item in data["cases"]:
                    case = item["name"]
                    outcome = parse(
                        group, case, 0, proof(case, item["calls"], item["oldSuccess"], item["line"])
                    )
                    self.assertTrue(outcome["passed"])
                    self.assertEqual(item, outcome)
                    seen[group, case] += 1
        self.assertEqual(seen, Counter((group, case) for group in "AB" for case in CALLS))


if __name__ == "__main__":
    unittest.main()
