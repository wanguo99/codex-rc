"""Offline INT-042, INT-089, INT-090 signal and rejected-evidence checks."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

import integrity_022 as probe
import integrity_022_results as review
import integrity_022_trace as timing
from scripts.build.common import digest


class IntegrityTests(unittest.TestCase):
    def test_scope_and_recovery_controls(self):
        for kind in timing.JOBS:
            row = timing.expected(kind)
            review.approved(row, "C", timing)
            self.assertEqual(row["replies"][0][0], 200 if kind == "unknown" else 404)
            self.assertEqual(row["replies"][0][1], kind == "unknown")
            self.assertEqual(len(row["samples"]), 4)
            self.assertEqual(row["order"][0], "H053" if kind == "retry-first" else "H054")

    def test_scope_and_status_anomalies_are_not_successful(self):
        for kind in ("blank", "expired"):
            rows = [probe.expected(k) for k in probe.JOBS] + [probe.complete("A")]
            row = rows[probe.JOBS.index(kind)]
            row.update(
                read=200,
                retry=200,
                readVisible=True,
                retryVisible=True,
                unchanged=kind == "blank",
                awaiting=False,
                unverified=False,
            )
            review.approved(row, "A", probe)
            self.assertFalse(probe.conforms(probe.ACTIVE, "A", dict(rows=rows)))
            with self.assertRaises(ValueError):
                review.approved(row, "C", probe)

    def test_wrong_order_replay_unknown_mutation_and_disclosures_rejected(self):
        for key, value in (
            ("order", ["H053", "H054"]),
            ("replies", [[404, False, [], False], [404, False, [], False]]),
            ("unchanged", 1),
            ("restored", False),
            ("archive", 3),
            ("unarchive", 2),
            ("private", "unsafe"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.approved(timing.expected("fresh") | {key: value}, "A", timing)
        row = timing.expected("expired")
        row["samples"][2] = ["unknown", False]
        with self.assertRaises(ValueError):
            review.approved(row, "C", timing)

    def test_sources_recheck_all_read_and_retry_results(self):
        records = review.common.load(review.PATH)
        pins = probe.fixed("022")
        self.assertEqual(len({r["attempt"] for r in records.values()}), 8)
        matrix = review.common.load(review.PATH.with_name("matrix.json"))
        for group in "ABCD":
            for prefix, module in review.INPUTS.items():
                run = records[prefix + group]
                fixture = run["rows"][0]["fixtures"]
                self.assertEqual(fixture["test_rust_p3_writes.py"], probe.P3)
                self.assertEqual(fixture["test_rust_p0_routes.py"], probe.legacy.FIXTURE)
                self.assertEqual(fixture[probe.legacy.PROBE], probe.BATCH)
                self.assertEqual(
                    fixture[probe.ACTIVE + ".py"],
                    digest(Path(probe.__file__).with_name(probe.ACTIVE + ".py")),
                )
                review.verify_run(group, module, run, matrix["groups"][group], pins, fixture)

    def test_historical_mismatch_and_decision_do_not_replace_each_other(self):
        records = review.common.load(review.PATH)
        for group in "ABCD":
            stopped = records[group]["rows"][1]
            row = stopped["observed"]["cases"][3]
            self.assertEqual(row["case"], "damaged")
            self.assertEqual(row["matchesExpectedRead"], group in "CD")
            self.assertTrue(row["matches017Decision"])
            bad = deepcopy(stopped["trace"])
            index = next(i for i, s in enumerate(bad) if s.startswith("INT H054 {"))
            item = json.loads(bad[index][len(probe.legacy.PREFIX) :])
            item["tablesUnchanged"] = False
            bad[index] = probe.legacy.PREFIX + json.dumps(item)
            with self.assertRaises(ValueError):
                review.checks(group, probe.STOPPED, probe, bad)
            with self.assertRaises(ValueError):
                review.checks(group, probe.STOPPED, probe, stopped["trace"][:-1])
