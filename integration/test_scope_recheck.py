"""INT-061. Check the independent receipt, T03 and process gates."""

import unittest

import scope_recheck as scope


class ScopeTests(unittest.TestCase):
    def test_receipt_and_recovery(self):
        row = dict(case=scope.GUARD, checks=[*scope.CHECKS, "FE3.account.scope"])
        self.assertTrue(scope.assess(row, {}))
        self.assertTrue(scope.assess(row, {"failureCounts": scope.HIDDEN}))
        for bad in ({"cards": 1}, {"unknown": 1}, {"review": 0}, {"draft": 0}, {"disabled": False}):
            self.assertFalse(scope.assess(row, {"failureCounts": scope.HIDDEN | bad}))
        for checks in (row["checks"][:-2], scope.HISTORICAL):
            self.assertFalse(scope.assess(row | {"checks": checks}, {}))
        legacy = dict(case=scope.LEGACY, checks=scope.HISTORICAL)
        self.assertTrue(scope.assess(legacy, {}))
        self.assertFalse(scope.assess(legacy | {"checks": scope.HISTORICAL[1:]}, {}))

    def test_reject_incomplete_or_failed_postcheck(self):
        for group, menu in (("A", "manual"), ("B", "automatic")):
            row = dict(case=scope.BINDING, group=group, checks=scope.MENU)
            report = dict(
                browser=dict(validated=True, stderr=False, menu=menu),
                service=dict(
                    checked=True, verified=True, distinct=True, links=2, closed=2, sinks=2, bytes=0, fresh=1
                ),
                channels=dict(
                    started=2, accepted=2, returned=2, closeRequested=2, disconnect1=1000, disconnect2=1005
                ),
                nodeExit=0,
                failures=[],
            )
            self.assertTrue(scope.assess(row, {"binding": report}))
            self.assertFalse(scope.assess(row, {}))
            self.assertFalse(scope.assess(row | {"group": "B" if group == "A" else "A"}, {"binding": report}))
            for bad in ({"nodeExit": 1}, {"failures": ["timeout"]}, {"channels": {}}):
                self.assertFalse(scope.assess(row, {"binding": report | bad}))
            for key, patch in (
                ("service", {"closed": 1}),
                ("service", {"bytes": 2}),
                ("service", {"verified": False}),
                ("service", {"distinct": False}),
                ("service", {"fresh": 0}),
                ("channels", {"returned": 1}),
                ("channels", {"disconnect2": 1006}),
                ("channels", {"otherClose": 1}),
                ("browser", {"stderr": True}),
            ):
                self.assertFalse(scope.assess(row, {"binding": report | {key: report[key] | patch}}))


if __name__ == "__main__":
    unittest.main()
