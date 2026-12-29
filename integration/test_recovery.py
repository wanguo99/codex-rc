"""Negative controls for the offline transfer and browser recovery reports."""

from itertools import product
import json
import unittest
from unittest.mock import patch

from paired import CLIENTS, ENGINES
import rollback_lab as lab
from rollback_results import COUNTS, STATUSES, observations, review


class RecoverySources(unittest.TestCase):
    def test_reviewed_batches_and_no_crossed_inputs(self):
        for number in ("001", "007"):
            matrix = lab.ROOT / "docs/acceptance" / number
            pins = lab.read_pins(lab.ROOT / f"integration/batches/{number}.json")
            freeze = lab.read(matrix / "freeze.json")
            lab.review(matrix, pins)
            self.assertEqual(freeze["versions"], lab.VERSIONS[pins[lab.BE]])
            for branch in pins:
                with self.subTest(batch=number, branch=branch), self.assertRaises(ValueError):
                    lab.review(matrix, pins | {branch: "0" * 40})
            for other in ("001", "006", "007"):
                if other != number:
                    with self.assertRaises(ValueError):
                        lab.review(matrix, lab.read_pins(lab.ROOT / f"integration/batches/{other}.json"))
            with patch.object(lab, "digest", return_value="0" * 64), self.assertRaises(ValueError):
                lab.review(matrix, pins)

    def test_changed_helpers_and_wrong_recovery_modes(self):
        with patch.object(lab, "digest", return_value="0" * 64), self.assertRaises(ValueError):
            lab.check_fixtures(lab.ROOT)
        for pair in ("AC", "BD"):
            self.assertEqual(lab.select_pair(list(pair), False, False), pair)
            for manual, restart in ((True, False), (False, True)):
                self.assertEqual(lab.select_pair([pair[1]], manual, restart), pair)
                for groups in (list(pair), [pair[0]], ["C", "D"]):
                    with self.assertRaises(ValueError):
                        lab.select_pair(groups, manual, restart)
            with self.assertRaises(ValueError):
                lab.select_pair([pair[1]], True, True)
        with self.assertRaises(ValueError):
            lab.select_pair(["A", "D"], False, False)

    def test_original_failures_stay_separate_from_manual_and_restart(self):
        base = lab.ROOT / "docs/acceptance/001"
        matrix = lab.read(base / "matrix.json")
        for pair in ("AC", "BD"):
            evidence = json.loads((base / f"recovery-{pair}.json").read_bytes())
            self.assertEqual(evidence["batch"], matrix["batch"])
            cases = {(g, "auto") for g in pair} | {(pair[1], "manual"), (pair[1], "restart")}
            expected = set(product(cases, ENGINES, ("desktop", "touch")))
            runs = {g: matrix["groups"][g]["run"] for g in "A" + pair}
            for row in evidence["results"]:
                case = (row["group"], row["mode"])
                expected.remove((case, row["engine"], row["view"]))
                self.assertEqual(row["runs"], runs)
                passed = case != (pair[1], "auto")
                self.assertIs(row["passed"], passed)
                if passed:
                    self.assertTrue(CLIENTS <= set(row["checks"]))
                    self.assertEqual(row["responses"], 2)
                else:
                    self.assertEqual(row["state"], "offline")
                    self.assertEqual(row["browserLine"], 133)
                    self.assertEqual([row[k] for k in ("authAttempts", "replays", "responses")], [0] * 3)
            self.assertFalse(expected)


class Recovery(unittest.TestCase):
    def setUp(self):
        self.batch = dict(batch="pair", groups={g: dict(run=g) for g in "AC"})
        self.row = dict(
            restored="C",
            assets=True,
            batch="pair",
            runs=dict(A="A", C="C"),
            rollback=COUNTS,
            source=COUNTS,
            imported=COUNTS | dict(web_sessions=0),
            independentInstances=True,
            authorityUnchanged=True,
            profileRevisions=[0, 1, 2],
            pendingConverted=2,
            testedStates=STATUSES,
            engine="chromium",
            view="touch",
            browser="1.0",
            passed=False,
            exit=1,
            checks=[],
            failure="login",
            connection=dict(
                policy="legacy",
                priorVerification=True,
                error=False,
                manuallyDisconnected=False,
                manual=False,
                state="offline",
                browserLine=133,
                authAttempts=0,
                replays=0,
                responses=0,
            ),
        )

    def test_no_late_failure_misclassified_as_login(self):
        self.assertIs(review(self.row, "auto", self.batch)["passed"], False)
        for key, value in (
            ("browserLine", 134),
            ("responses", 1),
            ("authAttempts", 1),
            ("priorVerification", False),
            ("manuallyDisconnected", True),
        ):
            with self.subTest(field=key), self.assertRaises(ValueError):
                review(self.row | dict(connection=self.row["connection"] | {key: value}), "auto", self.batch)
        for difference in (
            dict(rollback=COUNTS | dict(users=0)),
            dict(imported=COUNTS),
            dict(checks=["FE7-devices"]),
            dict(batch="other"),
            dict(pendingConverted=0),
        ):
            with self.assertRaises(ValueError):
                review(self.row | difference, "auto", self.batch)

    def test_interaction_counts_and_modes(self):
        row = self.row | dict(passed=True, exit=0, checks=sorted(CLIENTS))
        del row["failure"]
        row["connection"] = row["connection"] | dict(
            authAttempts=1, replays=1, responses=2, browserLine=0, state="online", manual=True
        )
        self.assertIs(review(row, "manual", self.batch)["passed"], True)
        for mode in ("auto", "restart"):
            with self.assertRaises(ValueError):
                review(row, mode, self.batch)
        for rows in ([row], [row, row]):
            with self.assertRaises(ValueError):
                observations(self.batch, "AC", "manual", rows)
        row["connection"]["responses"] = 3
        with self.assertRaises(ValueError):
            review(row, "manual", self.batch)
