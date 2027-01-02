"""Login is still valid for the two synthetic target failures."""

import json
import unittest
import quota_scope_023_results as report


def samples():
    stable = dict(
        requestIdPresent=True, sessionStable=True, nativeAccountStable=True, hidden=True, sameEpochAfter=False
    )
    return [
        dict(
            case="epoch",
            native=1,
            status=409,
            code="STALE_SCOPE",
            onlineAfter=True,
            pendingAfterReconnect=True,
            socketAccepted=False,
            **stable,
        ),
        dict(case="fresh", native=2, available=True, replacement=True),
        dict(
            case="transport",
            native=3,
            status=503,
            code="TARGET_READ_UNAVAILABLE",
            onlineAfter=False,
            pendingAfterReconnect=None,
            socketAccepted=None,
            **stable,
        ),
        dict(case="complete", native=3, writes=0),
    ]


class LoginControls(unittest.TestCase):
    def test_401_must_not_replace_target_rejection(self):
        rows = samples()
        self.assertEqual(report.validate(rows), {"epoch": 0, "transport": 0})
        rows[2].update(status=401, code="AUTH_REQUIRED")
        self.assertEqual(report.validate(rows), {"epoch": 0, "transport": 1})
        rows[0].update(status=401, code="SESSION_REQUIRED")
        self.assertEqual(report.validate(rows), {"epoch": 1, "transport": 1})

    def test_different_target_refusals_are_recorded(self):
        rows = samples()
        rows[0].update(status=503, code="TARGET_READ_UNAVAILABLE")
        rows[2].update(status=409, code="STALE_SCOPE")
        self.assertEqual(report.validate(rows), {"epoch": 0, "transport": 0})

    def test_missing_conditions_or_unsafe_fields(self):
        for index, change in (
            (0, dict(native=True)),
            (0, dict(sessionStable=False)),
            (0, dict(sameEpochAfter=True)),
            (0, dict(onlineAfter=False)),
            (1, dict(replacement=False)),
            (2, dict(hidden=False)),
            (2, dict(nativeAccountStable=False)),
            (2, dict(status=401)),
            (2, dict(requestId="unsafe")),
            (2, dict(requestIdPresent=False)),
            (3, dict(writes=1)),
        ):
            rows = samples()
            rows[index].update(change)
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                report.validate(rows)

    def test_only_complete_program_logs(self):
        rows = samples()
        raw = "\n".join("Q23 " + json.dumps(row) for row in rows)
        log = raw + "\nPASS: 10 v2 HTTP operations validated against the reference route models"
        self.assertEqual(report.cases("D", log, revoke=True), rows)
        for group, changed in (
            ("B", log),
            ("D", raw),
            ("D", log.replace("10 v2", "7 v2")),
            ("D", "extra\n" + log),
        ):
            with self.assertRaises(ValueError):
                report.cases(group, changed, revoke=True)
