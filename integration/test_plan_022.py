"""Offline checks for 022 B. No target, browser or service is needed."""

from hashlib import sha256
from pathlib import Path
import unittest

from batch import FE, ROOT, git, read_pins
import goal_flows
import plan_018
import plan_022 as base
import plan_022_guard as guards
import plan_022_results as audit
from scripts.build.common import digest


def trace(details, *actions):
    events = []
    codes = ["H020", "H045", "H067", "H086"] + ["H088"] * (details - 1) + [*actions, "H088"]
    for seq, code in enumerate(codes, start=1):
        events.append([seq, 1, "request", seq, code])
        events.append([seq, 1, "response", seq, 200])
    return events


class GoalPermissionTests(unittest.TestCase):
    def test_022_reviewed_drivers(self):
        path = ROOT / "integration/batches/022.json"
        self.assertEqual(digest(path), base.LOCK)
        commit = read_pins(path)[FE]

        def body(name):
            return git(ROOT, "show", f"{commit}:scripts/frontend_acceptance/{name}")

        for name, expected in (goal_flows.COMMON | base.FIXTURES).items():
            self.assertEqual(sha256(body(name)).hexdigest(), expected, name)
        joined = b"".join(
            name.encode() + b"\0" + sha256(body(name)).digest() for name in sorted(goal_flows.INPUTS)
        )
        self.assertEqual(sha256(joined).hexdigest(), goal_flows.REVIEWED_017)
        for case, command in (base.CASES | guards.CASES).items():
            self.assertEqual(command, plan_018.CASES[case])

    def test_do_not_mix_access_and_reconnect(self):
        for group, scenarios in (("D", list(base.CASES)), ("B", list(guards.CASES)), ("B", [])):
            with self.subTest(group=group, cases=scenarios), self.assertRaises(ValueError):
                base.prepare(Path("."), ["clients", *scenarios], group)
        with self.assertRaises(ValueError):
            guards.prepare(Path("."), ["clients", *base.CASES], "B")

    def test_only_guard_accepts_one_settings_change(self):
        def valid(case, size, *writes):
            return audit.traffic(case, trace(size, *writes), set(audit.READS))["matches"]

        self.assertTrue(valid("scope-revoke", 4))
        self.assertFalse(valid("scope-revoke", 2))
        self.assertTrue(valid("limit-permission", 2, "H074"))
        self.assertFalse(valid("limit-proposal", 2, "H107"))
        self.assertFalse(valid("limit-permission", 2, "H089"))
        self.assertFalse(valid("scope-revoke", 4, "unclassified"))
        for case in guards.CASES:
            self.assertTrue(valid(case, 6, "H107"))
            self.assertFalse(valid(case, 6))
            self.assertFalse(valid(case, 6, "H107", "H107"))
            self.assertFalse(valid(case, 6, "H107", "H096"))
            # A settings change after the final refresh cannot prove this input.
            wrong = trace(6, "H107")
            wrong[-4][-1], wrong[-2][-1] = wrong[-2][-1], wrong[-4][-1]
            self.assertFalse(audit.traffic(case, wrong, set(audit.READS))["matches"])

    def test_headers_do_not_prove_completed_read(self):
        events = trace(2)
        events.append([7, 1, "failed", 6])
        counts = audit.traffic("limit-proposal", events, set(audit.READS))
        self.assertFalse(counts["matches"])
        self.assertEqual(counts["reads"]["H088"], [2, 1])
        self.assertEqual(counts["incomplete"], [[6, "H088", 200, True]])
        with self.assertRaises(ValueError):
            audit.traffic("limit-proposal", events + [[8, 1, "failed", 8]], set(audit.READS))

    def test_revocation_excludes_browser_only_summary(self):
        ids = [
            "W19-022",
            "FE13.goalScope.revoked",
            "FE3.account.scope",
            "FE13.goalScope.targets",
            "FE13.goalScope.edit",
            "FE13.goalScope.peer",
        ] + ["FE8.H088.goal", "FE8.H088.plan"] * 2
        row = dict(case="scope-revoke", view="touch", checks=[*ids, "FE13.goalScope.native"])
        check = dict(viewport=dict(width=390, height=844), input="touch")
        report = dict(
            backend="python",
            case="revoke",
            summary=False,
            checks=[dict(check, id=item) for item in ids],
            serviceChecks=[{"id": "FE13.goalScope.native"}],
        )
        self.assertTrue(audit.profile(row, report))
        for change in (dict(summary=True), dict(case="preview"), dict(backend="rust")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.profile(row, report | change)
        with self.assertRaises(ValueError):
            audit.profile(row | dict(view="desktop"), report)
        with self.assertRaises(ValueError):
            audit.profile(
                row,
                report
                | dict(serviceChecks=[], checks=report["checks"] + [dict(check, id=row["checks"][-1])]),
            )
