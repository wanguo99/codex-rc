"""Offline falsification tests for INT-035 navigation diagnostics."""

from pathlib import Path
import unittest

import pending_reload_results as reader


class PendingReload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = reader.read(reader.DOC / "pending-reload.json")
        cls.runs = cls.record["batches"]["018"]["runs"]
        cls.ordinary, cls.control = cls.runs["A"]["rows"]

    def test_checked_probes_and_attempts(self):
        driver = reader.driver
        for key, path in (
            ("reader", reader.__file__),
            ("driver", driver.__file__),
            ("observer", driver.SCRIPT),
        ):
            self.assertEqual(self.record[key], reader.digest(Path(path)))
        self.assertEqual(self.record["fixtures"], driver.navigation_019.FIXTURES)
        for label, batch in self.record["batches"].items():
            old = batch["runs"]["blank-webkit"]
            self.assertEqual(batch["batch"], driver.LOCKS[label][0])
            self.assertEqual((old["passedPilots"], len(old["rows"])), (4, 8))
            self.assertEqual({r["view"] for r in old["rows"]}, {"desktop", "touch"})
        with self.assertRaises(ValueError):
            driver.instrument("async function observe(page) {" * 2)

    def test_correlate_bootstrap_by_request_identity(self):
        trace = [
            [1, 1, "request", 1, "H070"],
            [2, 1, "request", 2, "H096"],
            [3, 1, "response", 2, 200],
            [4, 1, "request", 3, "H028"],
            [5, 1, "response", 1, 200],
            [6, 1, "request", 4, "H108"],
            [7, 1, "response", 4, 200],
            [8, 1, "request", 5, "H070"],
            [9, 1, "response", 5, 200],
        ]
        self.assertEqual(reader.partition(trace)["afterBootstrap"], [["H108", 4, True], ["H070", 5, True]])
        for broken in [trace[:-1], trace + [[10, 1, "failed", 5]], trace + [[10, 1, "request", 6, "H096"]]]:
            with self.assertRaises(ValueError):
                reader.partition(broken)

    def test_keep_failure_separate_from_intercept(self):
        self.assertEqual(self.ordinary["failedAt"], "FE3.account.scope")
        self.assertEqual(self.ordinary["serviceChecks"], 0)
        self.assertEqual(reader.effect(self.ordinary), "synchronous-old-fetch")
        self.assertEqual(reader.effect(self.control), "held-no-old-fetch")
        self.assertEqual(reader.effect(self.runs["B"]["rows"][0]), "delivered-no-old-fetch")
        for row in (self.control, self.ordinary):
            self.assertEqual(reader.effect(row | {"untilBootstrap": []}), "not-demonstrated")
            self.assertEqual(reader.effect(row | {"serviceChecks": 0, "failedAt": None}), "not-demonstrated")

    def test_no_delivery_no_causal_inference(self):
        for row, marker in [
            (self.control, "held"),
            (self.control, "revision"),
            (self.ordinary, "synchronous"),
            (self.ordinary, "beforeHide"),
            (self.ordinary, "pendingAccess"),
        ]:
            reduced = [r for r in row["steps"] if r[0] != marker]
            self.assertEqual(reader.effect(row | {"steps": reduced}), "not-demonstrated")

    def test_reject_swapped_activation_and_unsanitized_labels(self):
        row = self.control
        for case, events in [
            (reader.driver.INPUT, row["steps"]),
            (reader.driver.CONTROL, [*row["steps"], ["arbitrary text", 10000]]),
            (reader.driver.CONTROL, row["steps"][::-1]),
            (reader.driver.CONTROL, [r for r in row["steps"] if r[0] != "hide"]),
        ]:
            with self.assertRaises(ValueError):
                reader.steps(events, case, 0)
