"""Delivery probes must bind the actual A build, original target and operation counts."""

from argparse import Namespace
import json
import unittest

from a_browser import command, selection, verified_response
from delivery_switch import CASES, CHECKS, receipts


class TestDeliverySwitch(unittest.TestCase):
    def setUp(self):
        self.served = dict(
            publicFiles=2,
            compressedFiles={"br": 1, "gzip": 1},
            manifestSha256="a" * 64,
            compressedSha256="b" * 64,
        )
        self.raw = self.served | dict(
            engine="chromium", backend="python", browserVersion="158.0", checks=[dict(id=k) for k in CHECKS]
        )
        self.facts = dict(first=["turn/start"], second=[], checks=4)

    def body(self, raw=None, facts=None):
        return json.dumps(raw or self.raw) + "\nNATIVE " + json.dumps(facts or self.facts)

    def test_browser_matrix(self):
        a = Namespace(cases=CASES, engines=("chromium", "firefox", "webkit"), views=("desktop", "touch"))
        self.assertEqual(len(set(selection(a))), 36)
        self.assertEqual(
            command("delivery_switch", "start-before", "touch")[-3:], ["--case", "start-before", "--narrow"]
        )
        self.assertNotIn("--case", command("answer_uncertain", None, "desktop"))
        for k in ("engines", "cases", "views"):
            with self.assertRaises(ValueError):
                selection(Namespace(**(vars(a) | {k: getattr(a, k) * 2})))

    def test_served_bytes_and_identity(self):
        verified_response(self.body(), self.served, True)
        for raw in (self.raw | dict(manifestSha256="c" * 64), self.raw | dict(compressedSha256="c" * 64)):
            with self.assertRaises(ValueError):
                verified_response(self.body(raw), self.served, False)
        for log in (self.body() + "\n" + self.body(), ""):
            with self.assertRaises(ValueError):
                verified_response(log, self.served, True)
        verified_response("", self.served, False)

    def test_exact_actions(self):
        for case in CASES:
            with self.subTest(case=case):
                expected = {
                    "start-before": [],
                    "start-after": ["turn/start"],
                    "steer-before": ["turn/start"],
                    "steer-after": ["turn/start", "turn/steer"],
                    "interrupt-before": ["turn/start"],
                    "interrupt-after": ["turn/start", "turn/interrupt"],
                }[case]
                data = self.body(facts=self.facts | dict(first=expected))
                self.assertTrue(receipts(data, 0, "chromium", 4, case)["passed"])
                self.assertFalse(receipts(data, 1, "chromium", 4, case)["passed"])

    def test_no_native_replay_or_cross_target(self):
        for detail in (dict(second=["turn/start"]), dict(first=["turn/start"] * 2), dict(checks=3)):
            with self.assertRaises(ValueError):
                receipts(self.body(facts=self.facts | detail), 0, "chromium", 4, "start-after")
        with self.assertRaises(ValueError):
            receipts(
                self.body(self.raw | dict(checks=self.raw["checks"][:-1])), 0, "chromium", 4, "start-after"
            )

    def test_failures_are_distinct_and_redacted(self):
        raw = self.raw | dict(
            checks=self.raw["checks"][:2], line=51, kind="timeout", failed="private message"
        )
        safe = receipts(self.body(raw), 1, "chromium", 4, "start-before")
        self.assertFalse(safe["passed"])
        self.assertEqual(safe["failure"], "unverified")
        self.assertNotIn("private", repr(safe))
        self.assertEqual(safe["line"], 51)
