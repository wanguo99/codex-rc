"""Keep the distinction between a pre-login timeout, a logged-in report and a guard failure."""

import unittest

import login_origin_results as results
from order_023_seen_results import read


class LoginOriginTest(unittest.TestCase):
    def test_failure_after_login_headers_or_second_post(self):
        case = read(results.ARCHIVE)["attempts"]["run"]["observations"][0]
        trace = [
            [1, 1, "request", 1, "H027"],
            [2, 1, "request", 2, "H028"],
            [3, 1, "request", 3, "H020"],
            [4, 1, "response", 3, 200],
            [5, 1, "request", 4, "H027"],
        ]
        for late in ([6, 1, "failed", 3], [6, 1, "request", 5, "H020"]):
            with self.subTest(event=late), self.assertRaises(ValueError):
                results.validate("run", case, results.network([*trace, late]), case["marks"])

    def test_missing_entry_is_historical_only(self):
        modes = read(results.ARCHIVE)["attempts"]
        old = modes["loss"]["meta"]
        results.check_tools("loss", old)
        for key in ("source", "attempt", "journal"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                results.check_tools("loss", old | {key: "0" * len(old[key])})
        with self.assertRaises(ValueError):
            results.check_tools("loss", old | {"tools": modes["recorded"]["meta"]["tools"]})
        results.check_tools("loss", modes["recorded"]["meta"])

    def test_fault_injection_cannot_silently_miss(self):
        modes = read(results.ARCHIVE)["attempts"]
        for name, item in modes.items():
            for row in item["observations"]:
                calls, marks = row["calls"], row["marks"]
                results.validate(name, row, calls, marks)
                for tag in {event for _, event in marks if event.startswith("cut")}:
                    with self.subTest(name=name, tag=tag), self.assertRaises(ValueError):
                        results.validate(name, row, calls, [m for m in marks if m[1] != tag])
                if row["checks"]:
                    with self.assertRaises(ValueError):
                        results.validate(name, row | {"checks": row["checks"][::-1]}, calls, marks)
                else:
                    with self.assertRaises(ValueError):
                        results.validate(name, row | {"nodeOutput": not row["nodeOutput"]}, calls, marks)
                    with self.assertRaises(ValueError):
                        results.validate(name, row, [*calls, dict(api="H020")], marks)
                    if row["case"] == "login-guard":
                        with self.assertRaises(ValueError):
                            results.validate(name, row | {"line": 98}, calls, marks)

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
