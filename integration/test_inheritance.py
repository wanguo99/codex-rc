"""Check HTTPS migration receipts without reading any local service state."""

import json
from pathlib import Path
import unittest

from inheritance_lab import expected, parse, review
from scripts.build.common import digest


def receipt(row):
    return b"INHERIT " + json.dumps(row).encode() + b"\n"


class Inheritance(unittest.TestCase):
    def test_published_observations_match_matrix_and_approved_probes(self):
        for number in ("001", "007"):
            with self.subTest(batch=number):
                self.compare_report(number)

    def compare_report(self, number):
        tools = Path(__file__).resolve().parent
        folder = tools.parent / "docs/acceptance" / number
        pins = json.loads((tools / "batches" / f"{number}.json").read_text())
        review(folder, pins)
        other = "007" if number == "001" else "001"
        with self.assertRaises(ValueError):
            review(folder, json.loads((tools / "batches" / f"{other}.json").read_text()))
        matrix = json.loads((folder / "matrix.json").read_text())
        report = json.loads((folder / "inheritance/report.json").read_text())
        self.assertEqual(report["batch"], matrix["batch"])
        self.assertEqual(set(report["programs"]), set("ACD"))
        for name, binary in report["programs"].items():
            self.assertEqual(binary, {k: matrix["groups"][name][k] for k in ("run", "binarySha256")})
        self.assertEqual(
            report["scripts"],
            {name: digest(tools / name) for name in ("inheritance_probe.py", "rollback_probe.py")},
        )
        self.assertEqual([row["group"] for row in report["results"]], list("CD"))
        for row in report["results"]:
            self.assertRegex(row.pop("log"), r"^[0-9a-f]{64}$")
            self.assertEqual(row.pop("exit"), 0)
            self.assertEqual(parse(row["group"], 0, receipt(row)), row)

    def test_import_and_restart_remain_separate_from_rollback(self):
        for group in ("C", "D"):
            row = parse(group, 0, receipt(expected(group)))
            self.assertEqual("".join(s["group"] for s in row["phases"]), "A" + group * 2 + "AA")
            self.assertEqual([s["orderBefore"] for s in row["phases"]], [0, 2, 3, 2, 3])
            self.assertEqual([s["readingBefore"] for s in row["phases"]], [0, 1, 2, 1, 2])
            self.assertEqual(sum(s["manualReconnect"] for s in row["phases"]), 1)
            self.assertEqual(row["source"], row["rollback"])
            self.assertEqual(row["imported"]["central_push_subscriptions"], 0)

    def test_incomplete_or_mixed_receipts_are_rejected(self):
        row = expected("D")
        stages = row["phases"]
        for invalid in (
            b"",
            receipt(row).replace(b'{"group":', b'{"group":"D","group":'),
            receipt(row) * 2,
            receipt(expected("C")),
            receipt(dict(row, phases=stages[:4])),
            receipt(dict(row, phases=[*stages[:3], stages[1], stages[-1]])),
            receipt(dict(row, imported=row["source"])),
            receipt(dict(row, passed=1)),
            receipt(dict(row, identity="not accepted")),
        ):
            with self.assertRaises(ValueError):
                parse("D", 0, invalid)
        for field, value in (
            ("manualReconnect", True),
            ("goalReads", 1),
            ("resume", 1),
            ("unknownReceipts", 0),
            ("confirmedReceipts", True),
            ("orderBefore", 2),
            ("readingAfter", 1),
            ("extra", "not accepted"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse(
                    "D",
                    0,
                    receipt(dict(row, phases=[*stages[:2], dict(stages[2], **{field: value}), *stages[3:]])),
                )

    def test_failed_receipts_preserve_the_last_completed_phase(self):
        first = expected("C")["phases"][:1]
        error = dict(group="C", passed=False, phases=first, stage="imported", step="history", line=1)
        self.assertEqual(parse("C", 1, receipt(error)), error)
        for change in (
            dict(step="text"),
            dict(stage="restart"),
            dict(line=True),
            dict(line=-1),
            dict(passed=True),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse("C", 1, receipt(dict(error, **change)))
        with self.assertRaises(ValueError):
            parse("C", 0, receipt(error))
        with self.assertRaises(ValueError):
            parse("C", 1, receipt(dict(error, stage="offline", step="rollback")))


if __name__ == "__main__":
    unittest.main()
