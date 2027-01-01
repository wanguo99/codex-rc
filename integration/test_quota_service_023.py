"""H064 evidence and the Web-login invalidation rule must fail independently."""

from copy import deepcopy
import json
import unittest

import quota_service_023_results as report


def samples():
    primary = [
        dict(case="foreign-cold", status=404, native=0),
        dict(case="concurrent", requests=2, native=1, secondHeadersMs=10, releaseMs=1010, bothMs=1100),
        dict(case="repeat-1", native=1, atMs=1150),
        dict(case="repeat-2", native=1, atMs=1200),
        dict(case="foreign-hot", status=404, native=1),
        dict(case="start-plus-30", atMs=30100, endMs=30200, native=1, same=True),
        dict(case="reply-plus-30", atMs=31200, endMs=31300, native=2, same=False),
        dict(case="native-switch", newEpoch=True, native=3),
        dict(case="rpc-refused", status=200, available=False, requests=3, native=4),
        dict(case="signed-out", status=401, native=4),
        dict(case="disabled", inFlight=401, after=401, hidden=True, native=5),
        dict(case="complete", native=5, writes=0),
    ]
    auth = dict(code="AUTH_REQUIRED", requestIdPresent=True, status=401)
    revoke = [
        dict(case="signed-out", native=0, **auth),
        dict(case="in-flight", native=1, pendingAfterDisable=False, socketAccepted=False, **auth),
        dict(case="after", native=1, writes=0, **auth),
    ]
    return [
        dict(attempt=name, observations={"B": rows, "D": deepcopy(rows)})
        for name, rows in (("first", primary), ("second", revoke))
    ]


class QuotaService(unittest.TestCase):
    def test_login_loss_requires_401_in_each_group_and_attempt(self):
        initial, cold = samples()
        cold["observations"] = dict(reversed(cold["observations"].items()))
        self.assertEqual(report.assess(initial, cold)["ruleExit"], 0)
        initial["observations"]["B"][10]["inFlight"] = 503
        cold["observations"]["D"][1].update(status=409, code="STALE_SCOPE")
        result = report.assess(initial, cold)
        self.assertEqual(result["ruleExit"], 1)
        self.assertFalse(result["sameStatusOnRepeat"])
        self.assertEqual(result["groups"]["B"]["primaryExit"], 1)
        self.assertEqual(result["groups"]["B"]["revocationExit"], 0)
        self.assertEqual(result["groups"]["D"]["primaryExit"], 0)
        self.assertEqual(result["groups"]["D"]["revocationExit"], 1)

    def test_both_agreeing_wrong_is_not_a_pass(self):
        initial, cold = samples()
        for group in "BD":
            initial["observations"][group][10]["inFlight"] = 503
            cold["observations"][group][1].update(status=503, code="TARGET_READ_UNAVAILABLE")
        result = report.assess(initial, cold)
        self.assertTrue(result["sameAcrossPrograms"] and result["sameStatusOnRepeat"])
        self.assertEqual(result["ruleExit"], 1)

    def test_bad_coverage_not_scored_as_plain_status_difference(self):
        for index, row, patch in (
            (0, 1, dict(native=True)),
            (0, 4, dict(native=2)),
            (0, 5, dict(atMs=29999)),
            (0, 5, dict(endMs=31010)),
            (0, 6, dict(atMs=31099)),
            (0, 7, dict(newEpoch=False)),
            (0, 10, dict(hidden=False)),
            (0, 10, dict(inFlight=200)),
            (1, 1, dict(requestIdPresent=False)),
            (1, 1, dict(status=503, code="STALE_SCOPE")),
            (1, 1, dict(status=401.0)),
            (1, 1, dict(items=[])),
            (1, 2, dict(writes=1)),
        ):
            with self.subTest(index=index, row=row, patch=patch), self.assertRaises(ValueError):
                inputs = samples()
                inputs[index]["observations"]["D"][row].update(patch)
                report.assess(*inputs)

    def test_distinct_attempts_complete_pairs(self):
        initial, cold = samples()
        with self.assertRaises(ValueError):
            report.assess(initial, dict(cold, attempt=initial["attempt"]))
        del cold["observations"]["D"]
        with self.assertRaises(ValueError):
            report.assess(initial, cold)

    def test_no_partial_or_unfiltered_logs(self):
        _, cold = samples()
        rows = cold["observations"]["B"]
        lines = ["Q23 " + json.dumps(row) for row in rows]
        end = "PASS: 7 v2 HTTP operations validated against the reference route models"
        raw = "\n".join([*lines, end])
        self.assertEqual(report.evidence("D", raw, revoke=True), rows)
        prefix = "Codex RC configuration is valid.\nHTTPS certificate SHA-256: " + "b" * 64 + "\n"
        full = prefix + raw.replace(end, "INT packaged\n" + end)
        self.assertEqual(report.evidence("B", full, revoke=True), rows)
        for bad in (
            full,
            raw.replace(end, ""),
            raw.replace(end, "extra\n" + end),
            raw.replace('"status":', '"status":401,"status":'),
            "\n".join([*reversed(lines), end]),
        ):
            with self.assertRaises(ValueError):
                report.evidence("D", bad, revoke=True)
