"""Keep the distinction between a pre-login timeout, a logged-in report and a guard failure."""

import unittest

import login_origin_results as results
from order_023_seen_results import read


class LoginOriginTest(unittest.TestCase):
    def test_unidentified_or_private_fields_are_rejected(self):
        for event in ("free-text", "begin", "login-state-ready extra"):
            with self.assertRaises(ValueError):
                results.states(["begin 1000000000000", event + " 1000000000001", "loaded 1000000000002"])

    def test_device_and_request_identity(self):
        for end in ([2, 1, "response", 5, 200], [2, 2, "response", 1, 200], [2, 1, "request", 2, "H096"]):
            with self.assertRaises(ValueError):
                results.network([[1, 1, "request", 1, "H027"], end])

    def test_retries_do_not_count_as_login(self):
        calls = results.network(
            [
                [1, 1, "request", 1, "H027"],
                [2, 1, "request", 2, "H027"],
                [3, 1, "response", 2, 200],
                [4, 1, "failed", 1],
            ]
        )
        self.assertEqual(
            calls,
            [
                dict(request=1, api="H027", start=1, failed=4),
                dict(request=2, api="H027", start=2, status=200, headers=3),
            ],
        )

    def test_unhandled_target_wait_and_missed_entry_are_independent(self):
        evidence = read(results.ARCHIVE)
        self.assertEqual(len(evidence["initial"]["calls"]), 4)
        modes = evidence["attempts"]
        for key, run in modes.items():
            self.assertEqual(run["pilot"]["state"], "passed")
            if key in {"run", "marker"}:
                self.assertEqual([row["state"] for row in run["observations"]], ["passed"] * 3)
                continue
            self.assertEqual("login_origin_loss.py" in run["meta"]["tools"], key == "recorded")
            first, guard = run["observations"]
            self.assertFalse(first["nodeOutput"])
            self.assertIn("uncaught", first["clues"])
            self.assertEqual(first["state"], "timeout")
            self.assertTrue(guard["nodeOutput"])
            self.assertEqual(
                (guard["failure"], guard["reason"], guard["state"]), ("login", "timeout", "failed")
            )
            for row in (first, guard):
                self.assertEqual(row["checks"], [])
                self.assertNotIn("H020", [r["api"] for r in row["calls"]])
                self.assertNotIn("login-state-ready", [tag for _, tag in row["marks"]])
                self.assertGreaterEqual(sum(tag == "cutChunk" for _, tag in row["marks"]), 2)
