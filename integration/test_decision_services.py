"""Refuse old status mappings, unsafe side effects and mismatched run receipts."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import decision_service_results as archive
from decision_services import ROOT, conforms, observations


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive.load(ROOT / "docs/acceptance/019/decision-services.json")

    def test_crosscheck_019(self):
        # Unit tests run without Git objects and the ephemeral matrix. The CLI rebuilds the fixtures.
        def fixtures(folder, group, pins):
            return next(x["fixtures"] for x in self.data["rows"] if x["group"] == group)

        with (
            patch.object(archive.probe, "fixed", return_value=self.data["pins"]),
            patch.object(archive.probe, "prepare", fixtures),
        ):
            self.assertEqual(archive.verify("019", self.data), {"passed": 4, "difference": 4})
            for bad in (
                dict(state="passed"),
                dict(exit=False),
                dict(ms=True),
                dict(run="unknown"),
                dict(binary=self.data["rows"][2]["binary"]),
                dict(trace=["RC restored"]),
                dict(observed=self.data["rows"][0]["observed"] | dict(native=False)),
            ):
                data = deepcopy(self.data)
                data["rows"][0].update(bad)
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    archive.verify("019", data)
            data = deepcopy(self.data)
            data["rows"].pop()
            with self.assertRaises(ValueError):
                archive.verify("019", data)

    def test_no_implicit_delivery_or_absence(self):
        ok = self.data["rows"][4]["observed"]
        self.assertTrue(conforms("H091", "C", ok))
        for key, value in dict(
            temporary=404, missing=503, reply=403, rejected=False, native=1, restored=False
        ).items():
            self.assertFalse(conforms("H091", "C", ok | {key: value}))

    def test_only_first_block_then_refusal(self):
        ok = self.data["rows"][7]["observed"]
        self.assertTrue(conforms("H101", "D", ok))
        for bad in (dict(offsetZeroOnly=False), dict(unchanged=False), dict(status=503, code="HTTP_503")):
            self.assertFalse(conforms("H101", "D", ok | dict(revoked=ok["revoked"] | bad)))
        self.assertFalse(conforms("H101", "D", ok | dict(short=ok["revoked"])))
        self.assertFalse(conforms("H101", "D", ok | dict(disk=403, diskCode="HTTP_403")))
        self.assertFalse(conforms("H101", "D", ok | dict(noTurn=False)))
        py = self.data["rows"][1]["observed"]
        self.assertFalse(conforms("H101", "A", py))
        self.assertTrue(conforms("H101", "A", py | dict(revoked=ok["revoked"])))

    def test_markers_are_ordered_and_service_specific(self):
        row = self.data["rows"][7]
        raw = "\n".join(row["trace"]).encode()
        self.assertEqual(observations(raw, "D", "H101"), row["observed"])
        for bad in (
            raw.replace(b"10 v2", b"9 v2"),
            raw.replace(b"INT rust", b"INT packaged"),
            raw.replace(b"RC upload 1 1", b"RC upload 1 0"),
            raw + b"\nRC no-turn",
        ):
            with self.assertRaises(ValueError):
                observations(bad, "D", "H101")

    def test_do_not_accept_duplicate_keys(self):
        with self.assertRaises(ValueError):
            archive.unique([("step", 1), ("step", 2)])
