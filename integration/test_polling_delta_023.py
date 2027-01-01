"""Polling diagnostics must keep cumulative failure counts separate from the restart."""

import json
import unittest

import polling_delta_023_results as review


def interrupted():
    return [
        "RC_ID network 1 begin login",
        "RC_ID network 1 200 login",
        "RC_ID network 2 begin login",
        "RC_ID network 2 200 login",
        "RC_ID network 3 begin brief outage",
        "RC_ID network 3 200 brief outage",
        "RC_ID network 4 begin normal outage and automatic retry",
        "RC_ID network 4 200 normal outage and automatic retry",
        "PASS Rust network F24-021 " + json.dumps(review.NETWORK),
        "RC_ID restart 1 begin login",
        "RC_ID restart 1 200 login",
        "RC_ID restart 2 begin login",
        "RC_ID restart 2 200 login",
        "RC_ID restart 3 begin failed retry preserves planned notice",
        "RC_ID restart 3 failed failed retry preserves planned notice",
        "RC_ID restart 4 begin same origin and database restart",
        "RC_ID restart 4 failed recovery acknowledgment",
        'Recovery state Rust restart 2 {"covered":false,"notice":"restart","visibility":"visible","offline":false}',
        'FAIL Rust restart recovery acknowledgment TimeoutError 479 GETs 1 POSTs 0 states ["restart"] streams '
        + json.dumps(review.RECOVERY_STREAMS),
        "FAIL Rust restart Browser regression rust_diff.py 40",
    ]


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

    def test_events_cannot_cross_case_or_verdict(self):
        success = review.transcript(interrupted(), "cut")
        self.assertEqual(success["requests"]["restart"]["4"]["result"], "failed")
        for i, j in ((7, 8), (8, 9), (16, 17), (16, 19), (11, 13)):
            with self.subTest(i=i, j=j), self.assertRaises(ValueError):
                rows = interrupted()
                rows.insert(j, rows.pop(i))
                review.transcript(rows, "cut")

    def test_reject_changed_start_end_or_phase(self):
        for i, event in (
            (4, "RC_ID network 3 begin login"),
            (5, "RC_ID network 3 200 normal outage and automatic retry"),
            (13, "RC_ID restart 3 begin brief outage"),
            (14, "RC_ID restart 3 failed same origin and database restart"),
            (16, "RC_ID restart 4 failed same origin and database restart"),
            (16, "RC_ID restart 4 failed login"),
        ):
            with self.subTest(event=event), self.assertRaises(ValueError):
                rows = interrupted()
                rows[i] = event
                review.transcript(rows, "cut")

    def test_reject_unexpected_wss_shape_or_types(self):
        for i, change in (
            (0, dict(closed=False)),
            (1, dict(notices=1)),
            (1, dict(maps=False)),
            (2, dict(visible=0)),
            (2, dict(extra="unreviewed")),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rows = interrupted()
                prefix, raw = rows[-2].split(" streams ")
                streams = json.loads(raw)
                streams[i].update(change)
                rows[-2] = prefix + " streams " + json.dumps(streams)
                review.transcript(rows, "cut")

    def test_control_is_not_a_clean_pass(self):
        rows = review.read(review.ARCHIVE)
        self.assertEqual([rows[k]["suite"]["exit"] for k in ("baseline", "cut")], [0, 1])
        cut = rows["cut"]["observed"]
        self.assertEqual(cut["streamMaps"], [1, 0, 1])
        self.assertEqual(cut["display"]["notice"], "restart")
        self.assertEqual(cut["requests"]["restart"]["4"]["end"], "recovery acknowledgment")
