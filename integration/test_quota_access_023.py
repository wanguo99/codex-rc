"""Protect the 023 H064 timeout and isolated target-owner withdrawal inputs."""

import json
import unittest

import quota_access_023_results as report


def samples():
    refusal = dict(hidden=True, envelope=True, stub=False, loginStable=True)
    revoked = dict(status=404, code="HTTP_404", native=3, **refusal)
    return [
        dict(
            case="timeout",
            status=503,
            code="TARGET_READ_UNAVAILABLE",
            native=1,
            onlineSameEpoch=True,
            sentLate=True,
            elapsedMs=20020,
            **refusal,
        ),
        dict(
            case="recovery", native=2, loginStable=True, onlineSameEpoch=True, fresh=True, authentications=1
        ),
        dict(case="owner-lost", bindingEnabled=True, ownerRemoved=True, sentLate=True, **revoked),
        dict(case="repeat", **revoked),
        dict(case="complete", native=3, writes=0),
    ]


class AccessControls(unittest.TestCase):
    def test_session_loss_is_not_a_target_refusal(self):
        rows = samples()
        self.assertFalse(any(report.validate(rows).values()))
        for index in (0, 2, 3):
            with self.subTest(index=index):
                rows = samples()
                rows[index].update(status=401, code="AUTH_REQUIRED")
                verdict = report.validate(rows)
                self.assertEqual(verdict[rows[index]["case"]], 1)
                self.assertEqual(sum(verdict.values()), 1)

    def test_conditions_required_independently(self):
        for index, condition in (
            (0, dict(elapsedMs=19999)),
            (0, dict(elapsedMs=26000)),
            (0, dict(onlineSameEpoch=False)),
            (0, dict(sentLate=False)),
            (0, dict(native=True)),
            (1, dict(authentications=2)),
            (1, dict(fresh=False)),
            (1, dict(onlineSameEpoch=False)),
            (2, dict(ownerRemoved=False)),
            (2, dict(sentLate=False)),
            (2, dict(bindingEnabled=False)),
            (2, dict(loginStable=False)),
            (2, dict(envelope=False)),
            (2, dict(hidden=False)),
            (3, dict(native=4)),
            (3, dict(status=200)),
            (3, dict(requestId="unexpected")),
            (4, dict(writes=1)),
        ):
            rows = samples()
            rows[index].update(condition)
            with self.subTest(index=index, condition=condition), self.assertRaises(ValueError):
                report.validate(rows)

    def test_no_partial_model_coverage_or_extra_output(self):
        rows = samples()
        raw = "\n".join("Q23 " + json.dumps(row) for row in rows)
        full = raw + "\nPASS: 10 v2 HTTP operations validated against the reference route models"
        self.assertEqual(report.cases("D", full, revoke=True), rows)
        for bad in (
            raw,
            full.replace("10 v2", "7 v2"),
            "extra\n" + full,
            full.replace('"native":', '"native":0,"native":'),
        ):
            with self.assertRaises(ValueError):
                report.cases("D", bad, revoke=True)
