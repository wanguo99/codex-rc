"""Keep the 023 INT-100 controls, failed callback assertion and phase evidence separate."""

import unittest
from hashlib import sha256

import quota_disabled_023_results as check


class QuotaDisabled(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.receipt.DOC / "quota-disabled.json")

    def test_attempts(self):
        runs = [self.data[k] for k in ("first", "session", "phases")]
        self.assertEqual(len({r["attempt"] for r in runs}), 3)
        self.assertEqual([r["exit"] for r in runs], [0, 1, 0])
        self.assertEqual([r["totals"]["fail"] for r in runs], [0, 3, 0])
        fixtures = [
            check.digest(check.first.FIXTURE),
            check.digest(check.session.FIXTURE),
            sha256(check.phases.fixture()).hexdigest(),
        ]
        self.assertEqual([r["fixture"] for r in runs], fixtures)
        self.assertEqual(self.data["phases"]["previous"], fixtures[1])
        service = check.read(check.receipt.DOC / "quota-service.json")["revocation"]
        self.assertEqual(service["attempt"], self.data["serviceAttempt"])

    def test_wrong_replies(self):
        rows = self.data["first"]["cases"]
        for item, name in zip(rows, check.STATUSES, strict=True):
            check.controls(item, name)
        for row in (
            dict(rows[0], authExpired=[]),
            dict(rows[1], code="AUTH_REQUIRED"),
            dict(rows[2], h064=[-30000, 0, 350, 30000]),
            dict(rows[4], authExpired=[200]),
        ):
            with self.assertRaises(ValueError):
                check.controls(row, row["name"])

    def test_wrong_identity(self):
        for mode in ("session", "phases"):
            for item, name in zip(self.data[mode]["cases"], check.VUE, strict=True):
                check.events(item, name, mode == "phases")
        pair, duplicate, replaced = self.data["phases"]["cases"]
        for row in (
            self.data["session"]["cases"][0],
            dict(pair, clears=[100, 200]),
            dict(duplicate, identity=[-30000, 100, 200]),
            dict(replaced, newPreserved=False),
            dict(replaced, releases=2),
        ):
            with self.assertRaises(ValueError):
                check.events(row, row["name"], True)
