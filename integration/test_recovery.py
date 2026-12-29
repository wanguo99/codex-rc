"""Negative controls for the offline transfer and browser recovery reports."""

import unittest

from paired import CLIENTS
from rollback_results import COUNTS, STATUSES, observations, review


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
