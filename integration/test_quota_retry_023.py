"""Offline negative controls. A failed transmission is never a second business read."""

import json
from pathlib import Path
import unittest

from batch import FE
from scripts.build.common import digest
import quota_retry_023 as driver
import quota_retry_023_results as results


class QuotaRetry(unittest.TestCase):
    def setUp(self):
        self.record = results.read(driver.receipt.DOC / "quota-retry.json")
        self.lines = ["TAP version 13"]
        for n, item in enumerate(self.record["cases"], 1):
            item = dict(item)
            failed = item.pop("state") == "failed"
            title = "INT-060 " + item["name"]
            self.lines.extend(
                ["# Subtest: " + title, ("not ok " if failed else "ok ") + str(n) + " - " + title]
            )
            if failed:
                self.lines.extend(
                    ["  error: 'H064 transport retry limit exceeded'", "  code: 'ERR_ASSERTION'"]
                )
            self.lines.append("# QUOTA " + json.dumps(item, separators=(",", ":")))
        self.lines += [
            "1..13",
            "# tests 13",
            "# pass 11",
            "# fail 2",
            "# cancelled 0",
            "# skipped 0",
            "# todo 0",
        ]
        self.text = "\n".join(self.lines)

    def test_source_and_count(self):
        self.assertEqual(self.record["runner"], digest(Path(driver.__file__)))
        self.assertEqual(self.record["fixture"], digest(driver.FIXTURE))
        self.assertEqual(self.record["pins"][FE], driver.SOURCE)
        self.assertEqual(
            self.record["run"], results.read(driver.receipt.DOC / "matrix.json")["groups"]["B"]["run"]
        )
        self.assertEqual(results.observations(self.text, 1), (self.record["totals"], self.record["cases"]))
        for item in self.record["cases"][:2]:
            self.assertEqual(item["h064"], [0, 350, 1050, 2450, 5250, 10250, 30000])
            self.assertEqual(item["business"], [0, 30000])

    def test_reject_success_wrong_reason_and_mixed_input(self):
        with self.assertRaises(ValueError):
            results.observations(self.text, 0)
        for old, new in (
            ("ERR_ASSERTION", "ERR_UNKNOWN"),
            ("1..13", "1..12"),
            ("persistent-body", "persistent-headers"),
            ('"abort":true', '"abort":false'),
            ('"samples":', '"other":'),
            ('"h070":[30000]', '"h070":[1050,30000]'),
        ):
            self.assertIn(old, self.text)
            with self.subTest(old=old), self.assertRaises(ValueError):
                results.observations(self.text.replace(old, new, 1), 1)

    def test_reject_extra_dispatch_and_misdated_business_read(self):
        row = dict(self.record["cases"][0])
        row.pop("state")
        name = row["name"]
        with self.assertRaises(ValueError):
            results.checked(row, name, False)
        capped = dict(
            row, h064=[0, 350, 30000], samples=[[29999, 1, 2, None, False], [30000, 2, 3, 2, False]]
        )
        self.assertEqual(results.checked(capped, name, False)["state"], "passed")
        with self.assertRaises(ValueError):
            results.checked(capped, name, True)
        for changed in (
            dict(capped, business=[0, 29999]),
            dict(capped, business=[0, 350, 30000]),
            dict(capped, h064=[0, 350, 1050, 30000]),
        ):
            with self.assertRaises(ValueError):
                results.checked(changed, name, False)
