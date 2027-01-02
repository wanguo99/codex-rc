"""Negative controls for the offline transfer and browser recovery reports."""

from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from paired import CLIENTS, ENGINES
import rollback_lab as lab
from rollback_results import (
    COUNTS,
    PRE_BOUNDARY,
    STATUSES,
    boundary_detail,
    boundary_rechecks,
    observations,
    review,
)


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
    def test_no_raw_error_or_undifferentiated_guard(self):
        values = dict(blocked=0, errors=1, categories=["load"])
        self.assertEqual(boundary_detail(values), values)
        for patch_values in (
            dict(errors=0),
            dict(categories=["message"]),
            dict(blocked=True),
            dict(url="extra"),
        ):
            with self.assertRaises(ValueError):
                boundary_detail(values | patch_values)
        with self.assertRaises(ValueError):
            review(self.row | dict(boundary=values), "auto", self.batch)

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

    def test_boundary_is_neither_login_failure_nor_success(self):
        batch = self.batch | {"batch": "0758f07e88b04e8ab9c79280b0d73ac0"}
        row = self.row | dict(
            batch=batch["batch"],
            restored="A",
            engine="webkit",
            view="touch",
            browser="27.2",
            failure="FE3.account.scope",
            checks=PRE_BOUNDARY,
            connection=self.row["connection"]
            | dict(state="online", authAttempts=1, replays=1, responses=2, browserLine=35),
        )
        first = review(row, "auto", batch)
        self.assertIs(first["passed"], False)
        self.assertEqual((first["failure"], first["state"]), ("FE3.account.scope", "online"))
        for delta in (
            dict(checks=PRE_BOUNDARY[:-1]),
            dict(passed=True),
            dict(restored="C"),
            dict(engine="firefox"),
            dict(failure="login"),
        ):
            with self.assertRaises(ValueError):
                review(row | delta, "auto", batch)
        ok = row | dict(
            passed=True,
            exit=0,
            checks=PRE_BOUNDARY + ["FE3.account.scope"] * 2,
            connection=row["connection"] | dict(browserLine=0),
        )
        del ok["failure"]
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "results.jsonl").write_text(json.dumps(ok))
            self.assertTrue(boundary_rechecks(batch, [first], [folder])[0]["passed"])
            with self.assertRaises(ValueError):
                boundary_rechecks(batch, [first], [folder, folder])
            with self.assertRaises(ValueError):
                boundary_rechecks(batch, [], [folder])
            (folder / "results.jsonl").write_text(json.dumps(ok | dict(view="desktop")))
            with self.assertRaises(ValueError):
                boundary_rechecks(batch, [first], [folder])
        self.assertFalse(first["passed"])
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
