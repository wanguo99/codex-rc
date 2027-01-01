"""Polling diagnostics must keep cumulative failure counts separate from the restart."""

import json
import unittest

import polling_delta_023_results as review


class PollingDeltaTests(unittest.TestCase):
    def test_interleaved_requests(self):
        rows = review.events(
            [
                "RC_ID restart 1 begin login",
                "RC_ID restart 2 begin same origin and database restart",
                "RC_ID restart 2 failed recovery acknowledgment",
                "RC_ID restart 1 200 recovery acknowledgment",
            ]
        )
        self.assertEqual(rows["restart"]["1"]["result"], "200")
        self.assertEqual(rows["restart"]["2"]["result"], "failed")

    def test_unmatched_or_untrusted_event(self):
        for item in ("", "1 401 login", "1 200 private", "1 begin login", "2 failed login"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                review.events(["RC_ID network 1 begin login"] + (["RC_ID network " + item] if item else []))

    def test_no_hidden_post_or_alternate_termination(self):
        first = "PASS Rust network F24-021 " + json.dumps(review.NETWORK)
        for change in (dict(posts=1), dict(jobs=1), dict(states=["restart", None]), dict(maps=True)):
            second = "PASS Rust restart F24-021 " + json.dumps(review.RESTART | change)
            with self.assertRaises(ValueError):
                review.transcript([first, second], "baseline")

    def test_control_is_not_a_clean_pass(self):
        rows = review.read(review.ARCHIVE)
        self.assertEqual([rows[k]["suite"]["exit"] for k in ("baseline", "cut")], [0, 1])
        cut = rows["cut"]["observed"]
        self.assertEqual(cut["streamMaps"], [1, 0, 1])
        self.assertEqual(cut["display"]["notice"], "restart")
        self.assertEqual(cut["requests"]["restart"]["4"]["end"], "recovery acknowledgment")
