"""Keep the original passing assertions and both short dispatch intervals independently visible."""

from hashlib import sha256
from pathlib import Path
import unittest

from batch import FE, ROOT, git
from decision_service_results import load
import quota_body_023 as probe
import quota_body_023_results as results
from scripts.build.common import digest


class Body(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(results.MATRIX.with_name("quota-body.json"))

    def test_inputs_and_timing(self):
        pins = probe.receipt_023.fixed("023")
        info = load(results.MATRIX)["groups"]["B"]
        for name, expected in probe.FIXTURES.items():
            self.assertEqual(sha256(git(ROOT, "show", pins[FE] + ":" + name)).hexdigest(), expected)
        self.assertIs(self.data["partial"], True)
        self.assertEqual(self.data["matrix"], digest(results.MATRIX))
        self.assertEqual(self.data["rule"], "W20-057")
        self.assertEqual(self.data["comparedMs"], results.interval(pins["main"]))
        rows = self.data["rows"]
        self.assertEqual([row["view"] for row in rows], ["desktop", "touch"])
        self.assertEqual(len({r["attempt"] for r in rows}), 2)
        for row in rows:
            self.assertEqual((row["batch"], row["group"]), (probe.receipt_023.ID, "B"))
            self.assertEqual((row["engine"], row["case"]), ("firefox", "body"))
            self.assertEqual(row["pins"], pins)
            self.assertEqual(row["fixtures"], probe.FIXTURES)
            self.assertEqual(row["runner"], digest(Path(probe.__file__)))
            self.assertEqual((row["run"], row["web"]), (info["run"], info["frontendSha256"]))
            self.assertEqual(row["errors"], results.RESPONSE_CUT)
            self.assertEqual(row["exit"], 0)
            width, height, method = results.VIEWS[row["view"]]
            self.assertEqual(row["viewport"], {"width": width, "height": height})
            self.assertEqual(row["input"], method)
            self.assertEqual(row["checks"], list(results.CHECKS))
            self.assertEqual(row["intervals"], results.measurements(row["events"]))
            self.assertIs(row["dispatchBelow30s"], True)
            self.assertLess(max(row["intervals"].values()), 30000)
            self.assertEqual(row["events"]["nativeReads"], 1)

    def test_reject_reconnect_cancellation_or_wrong_counts(self):
        real = self.data["rows"][0]["events"]
        for error in (
            {"opens": 2},
            {"closes": 1},
            {"cuts": 0},
            {"navigations": 1},
            {"held": True},
            {"cancelled": 1},
            {"serviceReads": 1},
            {"dispatches": 3},
            {"nativeReads": 0},
            {"elapsed": real["elapsed"] + 1},
            {"dispatchInterval": 0},
            {"networkInterval": -1},
        ):
            with self.assertRaises(ValueError):
                results.measurements(real | error)

    def test_views_cannot_be_exchanged(self):
        source = self.data["rows"][1]
        checks = [
            dict(id=k, check=v, viewport=source["viewport"], input=source["input"])
            for k, v in results.CHECKS.items()
        ]
        assets = self.data["assets"]
        raw = dict(source, backend="python", browserVersion=source["browser"], checks=checks, **assets)
        results.view_details(raw, "touch", assets)
        with self.assertRaises(ValueError):
            results.view_details(raw, "desktop", assets)
        for error in ({"failed": "fixture"}, {"case": "steady"}, {"manifestSha256": ""}):
            with self.assertRaises(ValueError):
                results.view_details(raw | error, "touch", assets)
