"""Ensure first failures, exact touches, read identity, writes and nonzero controls remain auditable."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

import supplement_018_reconnect as probe
import supplement_018_reconnect_results as audit


class ReconnectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = audit.read(audit.BASE / "reconnect.json")
        cls.normal, cls.broken, cls.detail, cls.cancel_b, cls.cancel_d, cls.first = cls.data["attempts"]
        cls.prior = cls.data["earlier"][0]["checks"]

    def test_historical_failures_remain_separate(self):
        old = audit.BASE.parent / "005" / "preference.jsonl"
        (failed,) = [
            r
            for r in map(json.loads, old.read_bytes().splitlines())
            if r["case"] == "draft" and r["group"] == "B" and r["view"] == "touch"
        ]
        self.assertFalse(failed["passed"])
        self.assertEqual((failed["line"], failed["checks"][-1]), (177, "FE6.2.disconnect.same"))
        catalog = (audit.BASE.parents[1] / "issues/recheck-catalog.jsonl").read_bytes().splitlines()
        for i, state in ((26, "failed"), (32, "timeout"), (42, "timeout"), (44, "failed"), (46, "failed")):
            entry = json.loads(catalog[i - 1])
            self.assertEqual((entry["case"], entry["state"]), ("draft", state))
        evidence = json.loads(catalog[25])["http"]
        self.assertIn([4258, 1, "request", 54, "H075"], evidence)
        self.assertIn([4280, 1, "response", 54, 202], evidence)
        self.assertIsNone(audit.native(b"no signal"))
        for wrong in (b"INT draft 1 2", b"INT draft 2 0 0 0 0 0 0\n" * 2, b"INT draft 2 0 0 0 0 0 X"):
            with self.assertRaises(ValueError):
                audit.native(wrong)

    def test_two_prior_inputs_and_six_instrumented_touches(self):
        matrix = audit.read(audit.BASE / "matrix.json")
        self.assertEqual(self.data["batch"], matrix["batch"])
        self.assertEqual(self.data["pins"], probe.fixed())
        self.assertEqual(
            self.data["groups"],
            {g: {k: matrix["groups"][g][k] for k in audit.replay_evidence.PROOF} for g in "BD"},
        )
        old = list(map(json.loads, (audit.PUBLIC / "paired.jsonl").read_bytes().splitlines()))
        self.assertEqual(len(self.data["earlier"]), 2)
        for original in self.data["earlier"]:
            (verified,) = [
                r
                for r in old
                if audit.rollup.identity(r) == audit.rollup.identity(original)
                and r["attempt"] == original["attempt"]
            ]
            self.assertEqual(verified, {k: original[k] for k in verified})
            audit.validate(original, self.prior, earlier=True)
        self.assertEqual(len({r["attempt"] for r in self.data["earlier"] + self.data["attempts"]}), 8)
        self.assertEqual(self.normal["state"], "finished")
        self.assertEqual(len(self.normal["rows"]), 12)
        self.assertEqual(
            [audit.rollup.identity(r) for r in self.normal["rows"]],
            list(audit.product("BD", ("clients", "draft"), ("chromium", "firefox", "webkit"), ["touch"])),
        )
        for record in self.normal["rows"]:
            self.assertEqual(record["state"], "passed")
            self.assertEqual(record["attempt"], self.normal["attempt"])
            if record["case"] == "draft":
                audit.validate(record, self.prior)
                for label in audit.ROUNDS:
                    self.assertEqual(record["rounds"][label], audit.actions(record["checks"], label))
                observed = audit.transport(audit.replay_trace.check(record["sequence"], successful=True))
                self.assertEqual(observed["writes"], record["writes"])
                self.assertEqual(observed["http"]["H079"], record["http"]["H079"])

    def test_changing_scope_tap_or_text_cannot_pass(self):
        sample = next(r for r in self.normal["rows"] if r["case"] == "draft")
        for label in (
            "INT.epoch.changed",
            "W15-104.restore",
            "W15-108.active",
            "INT.action.same.after.1",
            "INT.action.changed.before.0",
            "W15-095.return",
            "W15-104.once",
        ):
            row = deepcopy(sample)
            row["checks"].remove(label)
            with self.assertRaises(ValueError):
                audit.validate(row, self.prior)
        for patch in (
            {"native": None},
            {"native": dict(sample["native"], allTurns=1)},
            {"sequence": []},
            {"writes": sample["writes"] + [[10000, 1, 1000, "H096", 200, None]]},
        ):
            with self.assertRaises(ValueError):
                audit.validate(sample | patch, self.prior)

    def test_each_control_requires_failure_at_its_exact_step(self):
        for group, fault in ((self.broken, "H075"), (self.detail, "H079"), (self.first, "first")):
            self.assertEqual(group["state"], "failed")
            self.assertEqual(group["injected"], fault)
            pilot, row = group["rows"][0], group["rows"][-1]
            self.assertEqual((pilot["case"], pilot["state"]), ("clients", "passed"))
            self.assertEqual(
                audit.rollup.identity(row),
                ("B", "draft-loss" if fault == "first" else "draft", "chromium", "touch"),
            )
            self.assertEqual(audit.control(row, fault), row.get("interruption"))
            for patch in (
                {"state": "passed"},
                {"exit": int(fault == "H079")},
                {"nodeOutput": False},
                {"native": dict(row["native"], ssh=1)},
            ):
                with self.assertRaises(ValueError):
                    audit.control(row | patch, fault)
            with self.assertRaises(ValueError):
                audit.control(row, "H075" if fault == "H079" else "H079")

    def test_recovered_status_does_not_pass_as_first(self):
        normal = self.first["rows"][1]
        self.assertTrue(audit.exact.assess(normal, {}))
        audit.validate(normal, self.prior)
        for record, accepted in ((self.detail, True), (self.first, False)):
            row = record["rows"][-1]
            event = row["interruption"]
            self.assertEqual(
                (event["firstOutcome"], event["retryStatus"], event["acceptedRetryAsFirst"]),
                ("failed", 200, accepted),
            )
            self.assertNotEqual(event["first"], event["retry"])
            changed = deepcopy(row)
            failure = next(e for e in changed["sequence"] if e[2] == "failed" and e[3] == event["first"])
            failure[2:] = ["response", event["first"], 200]
            with self.assertRaises(ValueError):
                audit.control(changed, record["injected"])
            with self.assertRaises(ValueError):
                audit.validate(row, self.prior)

    def test_signal_diagnostics_not_credited_to_originals(self):
        self.assertTrue(all("cancellation" not in r for r in self.normal["rows"]))
        for group in (self.cancel_b, self.cancel_d):
            self.assertEqual(group["state"], "finished")
            for row in group["rows"]:
                if row["case"] == "clients":
                    continue
                audit.validate(row, self.prior)
                self.assertEqual(row["cancellation"], audit.cancellation(row))
                changed = deepcopy(row)
                changed["http"]["H102"]["failed"] = 10
                with self.assertRaises(ValueError):
                    audit.cancellation(changed)

    def test_runners_match_snapshot(self):
        for run in self.data["attempts"]:
            tool = (
                audit.cancel
                if run["diagnostic"]
                else {"H079": audit.detail, "first": audit.exact}.get(run["injected"], probe)
            )
            file = Path(tool.__file__)
            self.assertEqual(run["tools"][file.name], audit.digest(file))
            self.assertEqual(run["batch"], self.data["batch"])


if __name__ == "__main__":
    unittest.main()
