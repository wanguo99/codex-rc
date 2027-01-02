"""010 stage 09 offline integrity checks against the published receipts and counterexamples."""

from copy import deepcopy
from hashlib import sha256
import unittest

import candidate_migration_results as subject
from candidate_migration_results import direct, lab, recovery
from migration_review import BROWSERS, encoded
from verify_matrix import checked


class MigrationReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stamp, cls.matrix = direct.sources()
        cls.reports = {k: checked(direct.PUBLIC / name) for k, name in direct.OUTPUT.items()}

    def browser(self, task, group, engine, view, success):
        mode = lab.PAIRS[task][1]
        names = "AC" if group in "AC" else "ABD"
        row = dict(
            batch=self.matrix["batch"],
            runs={g: self.matrix["groups"][g]["run"] for g in names},
            restored=group,
            engine=engine,
            view=view,
            browser=BROWSERS[engine],
            assets=True,
            independentInstances=True,
            authorityUnchanged=True,
            source=recovery.COUNTS,
            rollback=recovery.COUNTS,
            imported=recovery.COUNTS | dict(web_sessions=0),
            testedStates=recovery.STATUSES,
            pendingConverted=2,
            profileRevisions=[0, 1, 2],
            passed=success,
            exit=int(not success),
            checks=recovery.PRE_BOUNDARY + ["FE3.account.scope"] * 2 if success else [],
            connection=dict(
                policy="legacy",
                priorVerification=True,
                error=False,
                manuallyDisconnected=False,
                manual=mode == "manual",
                afterManualRestart=mode == "restart",
                authAttempts=int(success),
                responses=2 * int(success),
                replays=int(success),
                browserLine=0 if success else 133,
                state="online" if success else "offline",
            ),
        )
        if not success:
            row["failure"] = "login"
        return row

    def receipt(self, task, report, previous=None, focus=None):
        outcome = subject.observed(task, report, self.matrix, focus)
        code = int(bool(outcome["failed"]))
        data = dict(
            source=self.stamp,
            task=task,
            phase="first" if previous is None else "recheck",
            first=previous,
            focus=focus,
            exit=code,
            complete=True,
            outcome=outcome,
            drivers={
                name: subject.digest(lab.candidate.TOOLS / name)
                for name in ("candidate_migration.py", "candidate_migration_lab.py")
            },
        )
        return dict(
            task=task,
            focus=focus,
            attempt=sha256(encoded(data, indent=2)).hexdigest(),
            report=outcome["report"],
            exit=code,
            completedUtc="2000-01-02T00:00:00+00:00" if previous else "2000-01-01T00:00:00+00:00",
        )

    def sample(self):
        attempts, web = [], {}
        for task in lab.TASKS:
            if task in lab.PAIRS:
                rows = [
                    self.browser(task, g, e, v, not (g == "C" and task == "AC-auto"))
                    for g, e, v in lab.selection(task)
                ]
                item = self.receipt(task, rows)
                web[item["attempt"]] = rows
            else:
                item = self.receipt(task, self.reports[task])
            attempts.append(item)
        first = next(t for t in attempts if t["task"] == "authority")
        attempts.append(self.receipt("authority", self.reports["authority"], first["attempt"]))
        return dict(source=self.stamp, attempts=attempts, browser=web)

    def test_direct_records_and_reject_other_batches(self):
        for task, source in self.reports.items():
            with self.subTest(task):
                actual = direct.inspect(self.stamp, self.matrix, task, source)
                self.assertTrue(actual)
                with self.assertRaises(ValueError):
                    direct.inspect(self.stamp, self.matrix, task, source | {"batch": "007"})
                if task == "triggers":
                    self.assertEqual(actual["C-imported"]["dials"], [0, 0, 0])
                    self.assertEqual(actual["D-imported"]["dials"], [0, 0, 0])

    def test_published_primary_and_repeat_counts_are_separate(self):
        book = checked(subject.INDEX)
        result = subject.summary(book)
        self.assertEqual(result, checked(subject.SUMMARY))
        self.assertEqual(len(result["first"]), 14)
        self.assertEqual(sum(t["cases"] for t in result["browsers"].values()), 48)
        self.assertEqual(sum(t["passed"] for t in result["browsers"].values()), 36)
        self.assertEqual(
            {r["focus"]: r["exit"] for r in result["rechecks"]},
            {None: 0, "C-chromium-desktop": 1, "D-chromium-desktop": 1},
        )

    def test_optional_service_captures_require_same_candidate(self):
        self.assertEqual(len(subject.service_drivers(self.stamp["pins"])), 18)
        for group in "CD":
            with self.assertRaises(ValueError):
                subject.service_report(self.matrix, self.stamp["pins"], group, {}, {"batch": "007"}, "0" * 64)

    def test_browser_program_state_and_mode_are_bound(self):
        task = "BD-manual"
        args = lab.selection(task)[0]
        original = self.browser(task, *args, True)
        focus = "-".join(args)
        self.assertEqual(subject.browsers(self.matrix, task, [original], focus)[focus]["responses"], 2)
        for edit in (
            dict(restored="C"),
            dict(imported=original["source"]),
            dict(browser="0"),
            dict(pendingConverted=True),
            dict(private="never publish"),
            dict(connection=original["connection"] | dict(manual=False)),
            dict(checks=original["checks"][:-1]),
            dict(runs={}),
            dict(view="touch"),
        ):
            with self.subTest(key=next(iter(edit))), self.assertRaises(ValueError):
                subject.browsers(self.matrix, task, [original | edit], focus)

    def test_recheck_can_differ_without_overwriting_first_attempt(self):
        book = self.sample()
        first = next(t for t in book["attempts"] if t["task"] == "AC-auto")
        focus = "C-chromium-desktop"
        report = [self.browser(first["task"], *focus.split("-"), True)]
        extra = self.receipt(first["task"], report, first["attempt"], focus)
        book["attempts"].append(extra)
        book["browser"][extra["attempt"]] = report
        result = subject.summary(book)
        self.assertEqual(result["browsers"]["C-auto"]["passed"], 0)
        self.assertEqual(result["rechecks"][-1]["passed"], 1)
        self.assertEqual(sum(v["cases"] for v in result["browsers"].values()), 48)
        for edit in (dict(focus=None), dict(completedUtc=first["completedUtc"]), dict(attempt="f" * 64)):
            edited = deepcopy(book)
            edited["attempts"][-1].update(edit)
            with self.assertRaises((ValueError, KeyError)):
                subject.summary(edited)

    def test_missing_and_duplicate_attempts_and_wrong_exit(self):
        original = self.sample()
        for kind in ("no-authority-repeat", "duplicate", "wrong-exit", "wrong-outcome", "mixed-batch"):
            book = deepcopy(original)
            if kind == "no-authority-repeat":
                book["attempts"].pop()
            elif kind == "duplicate":
                book["attempts"].append(book["attempts"][0])
            elif kind == "wrong-exit":
                book["attempts"][0]["exit"] = 1
            elif kind == "wrong-outcome":
                book["attempts"][0]["report"] = "f" * 64
            else:
                book["source"]["number"] = "007"
            with self.subTest(kind), self.assertRaises(ValueError):
                subject.summary(book)

    def test_archived_attempt_index(self):
        if subject.INDEX.exists():
            self.assertEqual(subject.summary(checked(subject.INDEX)), checked(subject.SUMMARY))


if __name__ == "__main__":
    unittest.main()
