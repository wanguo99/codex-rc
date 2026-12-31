"""Reject URL-only matches, partial suites and duplicate sends in INT-010 evidence."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from batch import ROOT, FE, git, read_pins
from scripts.build.common import digest
import supplement_018_delivery as probe


class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = ROOT / "docs/acceptance/018"
        cls.report = json.loads((folder / "delivery.json").read_bytes())
        cls.matrix = json.loads((folder / "matrix.json").read_bytes())
        cls.rows = cls.report["attempts"][-1]["rows"]

    def test_frozen_inputs_and_failed_preparation(self):
        pins = read_pins(probe.PINS)
        self.assertEqual(digest(probe.PINS), probe.PINS_SHA)
        self.assertEqual(self.report["batch"], self.matrix["batch"])
        self.assertEqual(self.report["frontend"], pins[FE])
        self.assertEqual(self.report["group"], "B")
        self.assertEqual(self.report["run"], self.matrix["groups"]["B"]["run"])
        self.assertEqual(self.report["web"], self.matrix["groups"]["B"]["frontendSha256"])
        self.assertRegex(self.report["driver"], r"^[0-9a-f]{64}$")
        first, retry = self.report["attempts"]
        self.assertNotEqual(first["attempt"], retry["attempt"])
        self.assertEqual((first["state"], first["phase"]), ("failed", "prepare"))
        self.assertEqual((retry["state"], retry["phase"]), ("finished", "complete"))
        self.assertEqual(
            first["rows"],
            [dict(engine=g, case=n, state="not-run") for g in probe.ENGINES for n in probe.SUITES],
        )

    def test_frozen_fixture_and_recorded_observations(self):
        script = git(ROOT, "show", read_pins(probe.PINS)[FE] + ":rust-" + probe.FIXTURE)
        self.assertEqual(sha256(script).hexdigest(), probe.SHA)
        diag = sha256(probe.observe(script.decode()).encode()).hexdigest()
        with self.assertRaises(ValueError):
            probe.observe(script.decode().replace("versions.west.epoch = epoch", ""))
        expected = [(engine, case) for engine in probe.ENGINES for case in probe.SUITES]
        self.assertEqual([(r["engine"], r["case"]) for r in self.rows], expected)
        for row in self.rows:
            name = row["case"]
            count = len(probe.SUITES[name])
            self.assertEqual((row["exit"], row["state"]), (0, "passed"))
            self.assertEqual(row["script"], probe.SHA if name == "original" else diag)
            self.assertEqual(
                row["tap"], dict(tests=count, **{"pass": count}, fail=0, cancelled=0, skipped=0, todo=0)
            )
            self.assertEqual(len(row["observations"]), 2 if name == "observe" else 0)
            for i, receipt in enumerate(row["observations"]):
                probe.validate(receipt, bool(i))

    def test_wrong_source_and_automatic_resend_are_rejected(self):
        current, stale = self.rows[1]["observations"]
        for key, value in (("posts", [409, 409]), ("writes", [1, 2, 2]), ("reads", []), ("private", "body")):
            with self.assertRaises(ValueError):
                probe.validate({**current, key: value}, False)
        for step in (0, 1):
            for change in ("path", "source", "status", "time"):
                edited = deepcopy(stale)
                selected = edited["reads"][step]
                if change == "path":
                    selected[3] = selected[2]
                elif change == "source":
                    selected[2][2] = False
                elif change == "status":
                    selected[3][1] = 403
                else:
                    selected[1] = selected[3][0]
                with self.assertRaises(ValueError):
                    probe.validate(edited, True)

    def test_filter_without_ordered_observations_is_insufficient(self):
        rows = [f"ok {i} - {name}" for i, name in enumerate(probe.SUITES["observe"], 1)]
        footer = ["# tests 2", "# pass 2", "# fail 0", "# cancelled 0", "# skipped 0", "# todo 0"]
        receipts = ["# RC_DELIVERY " + json.dumps(r) for r in self.rows[1]["observations"]]
        probe.parse("observe", "\n".join(receipts + rows + footer), 0)
        for content in (rows, receipts + rows[:1], receipts + rows[::-1], receipts[::-1] + rows):
            with self.assertRaises(ValueError):
                probe.parse("observe", "\n".join(content + footer), 0)
