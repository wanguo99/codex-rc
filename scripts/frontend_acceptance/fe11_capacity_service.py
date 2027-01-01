"""Exact H088 checklist limits on the in-process ASGI and native event fixture.

From the repository root run
PYTHONPATH=backend:tests .venv/bin/python -B scripts/frontend_acceptance/fe11_capacity_service.py
"""

import unittest

from codex_rc.plan_proposals import checklist_issue
from test_plan_history import PlanHistoryTests


def rows(last: int):
    """500 rows. The longest row has 4096 Unicode characters."""
    return [
        {
            "step": "测" * (4096 if n == 249 else last if n == 499 else 392),
            "status": "inProgress" if n == 249 else "completed" if n < 249 else "pending",
        }
        for n in range(500)
    ]


class Capacity(PlanHistoryTests):
    async def test_exact_capacity(self):
        previous = None
        for size in (199999, 200000, 200000, 200001):
            steps = rows(size - 199312)
            self.assertEqual(sum(len(row["step"]) for row in steps), size)
            self.assertEqual(len(steps), 500)
            self.assertEqual(max(len(row["step"]) for row in steps), 4096)
            issue = checklist_issue(steps)
            self.event(turnId="first", plan=steps)
            data = await self.details()
            marker = data["thread"]["planReportId"]
            self.assertTrue(marker)
            if previous:
                self.assertNotEqual(marker, previous["thread"]["planReportId"])
            if size <= 200000:
                self.assertIsNone(issue)
                self.assertIsNone(data["planIssue"])
                self.assertEqual(data["plan"], {"turnId": "first", "steps": steps})
                self.assertGreater(data["planConfirmedAt"], 0)
                if previous and data["plan"] == previous["plan"]:
                    self.assertEqual(data["thread"]["planRevision"], previous["thread"]["planRevision"])
            else:
                self.assertIn("200000", issue)
                self.assertEqual(data["planIssue"], issue)
                self.assertEqual(data["plan"], previous["plan"])
                self.assertEqual(data["planConfirmedAt"], previous["planConfirmedAt"])
            previous = data
        await self.history.drain()
        await self.reconnect()
        restored = await self.details()
        self.assertIsNone(restored["thread"]["planReportId"])
        self.assertIsNone(restored["planIssue"])
        self.assertIsNone(restored["plan"])
        self.assertEqual(restored["lastPlan"], previous["plan"])
        self.assertEqual(restored["lastPlanConfirmedAt"], previous["planConfirmedAt"])
        self.assertFalse(self.calls("thread/resume"))
        self.assertFalse(self.calls("turn/start"))


if __name__ == "__main__":
    unittest.main(defaultTest="Capacity.test_exact_capacity", verbosity=2)
