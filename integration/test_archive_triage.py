"""Classify from pinned expectations, keep archive failures and isolate the private retry list."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from archive_triage import Oracle, classify, compare, evidence, nearby, rows_for, run, select, verify


GROUP = "catalog_search_pair-rust-"
ITEM = GROUP + "chromium"
STAGE = "W09-034.blocked"
RULE = dict(id=STAGE, scope="Rust H090 占位", check="scripts/frontend_acceptance/catalog_search_pair.mjs:409")
TASK = Oracle("catalog_search_pair", "frozen.jsonl:6", ("W09-034",), (RULE,), ("search",), "desktop")


def miss(**extra):
    return (
        dict(
            status="failed",
            reason="capture",
            failure="assertion",
            stage=STAGE,
            sourceLine=35,
            affected=["W09-034"],
            engine="chromium",
        )
        | extra
    )


def observed():
    return dict(status="observed", engine="chromium")


class ArchiveTriage(unittest.TestCase):
    def test_variant_and_view_are_separate(self):
        self.assertEqual(nearby(dict(entry="catalog_search_pair", args=["--narrow"])), ["search"])
        self.assertEqual(
            nearby(dict(entry="plan_clarification_pair", args=[], env={"FE8_START_ACTIVE": "1"})),
            ["task-views-steer"],
        )
        self.assertEqual(nearby(dict(entry="interaction_approvals_pair", args=["--family", "command"])), [])
        self.assertEqual(
            nearby(dict(entry="delivery_scope_pair", args=["--case", "epoch"])), ["delivery-scope-epoch"]
        )

    def test_real_marker_and_source_must_match(self):
        self.assertEqual(classify(miss(), TASK), ("旧能力断言", "catalog_search_pair.mjs:411"))
        self.assertEqual(classify(miss(sourceLine=42), TASK), ("断言待查", ""))
        self.assertEqual(classify(miss(failure="timeout"), TASK), ("等待超时", ""))
        other = Oracle(
            TASK.entry, TASK.ref, TASK.expected, (dict(RULE, check="other.mjs:409"),), (), TASK.view
        )
        self.assertEqual(classify(miss(), other), ("负例标签待核", ""))
        self.assertEqual(classify(miss(stage="W09-035.blocked"), TASK), ("断言待查", ""))
        self.assertEqual(classify(miss(failure="unverified-report"), TASK), ("证据不足", ""))

    def test_async_marker_is_not_a_failure_attribution(self):
        case = Oracle("catalog_inspection_pair", "ref", (), (), (), "touch")
        row = miss(stage="login", sourceLine=74, failure="timeout")
        self.assertEqual(classify(row, case), ("候选旧分支", "catalog_inspection_pair.mjs:74"))
        self.assertEqual(classify(row, TASK), ("等待超时", ""))

    def test_shared_goal_wait_needs_the_stage_and_matching_historic_case(self):
        case = Oracle("goal_usage_pair", "ref", (), (dict(id="FE8.Rust.goal"),), (), "desktop")
        row = miss(stage="FE8.H088.goal", sourceLine=108, failure="timeout")
        self.assertEqual(classify(row, case), ("候选旧分支", "task_fixture_pair.mjs:108"))
        self.assertEqual(classify(row, TASK), ("等待超时", ""))
        self.assertEqual(classify(dict(row, stage="login"), case), ("等待超时", ""))

    def test_malformed_diagnostics_or_uncorrelated_input_are_rejected(self):
        jobs = {ITEM: TASK}
        verify({ITEM: [(1, miss())]}, jobs)
        for change in (
            dict(failure="details"),
            dict(reason="raw"),
            dict(sourceLine=True),
            dict(stage=False),
            dict(reason="earlier-oracle"),
            dict(stage="W09-034/secret"),
            dict(affected=["W09-035"]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify({ITEM: [(1, miss(**change))]}, jobs)
        with self.assertRaises(ValueError):
            verify({"wrong": [(1, observed())]}, jobs, True)
        with self.assertRaises(ValueError):
            verify({}, jobs, False)
        with self.assertRaises(ValueError):
            verify({"prior": [(1, miss(stage="bad\\ntext"))]})

    def test_same_job_cross_group_engine_and_retry_history(self):
        h = {"C": {ITEM: [(1, miss())]}, "D": {ITEM: [(8, observed())]}}
        self.assertEqual(compare("C", h, ITEM), ("另一组吻合", ["8/吻合"], []))
        h["D"][ITEM] = [(8, miss())]
        self.assertEqual(compare("C", h, ITEM)[0], "样本不全")
        h["C"][GROUP + "webkit"] = [(9, observed())]
        self.assertEqual(compare("C", h, ITEM)[0], "其他内核吻合")
        h["C"][GROUP + "webkit"] = [(9, miss(failure="timeout"))]
        self.assertEqual(compare("C", h, ITEM)[0], "失败特征不同")
        h["C"][GROUP + "webkit"] = [(9, miss())]
        h["C"][GROUP + "firefox"] = [(10, miss())]
        self.assertEqual(compare("C", h, ITEM)[0], "四条失败特征一致")
        h["C"][ITEM].append((12, observed()))
        self.assertEqual(compare("C", h, ITEM)[0], "复跑吻合")

    def test_same_profile_observation_never_changes_a_failed_archive(self):
        histories = {
            "A": {"catalog_search_pair-python-chromium": [(6, observed())]},
            "C": {ITEM: [(8, miss())]},
            "D": {ITEM: [(11, observed())]},
        }
        controls = evidence(
            [
                ["c.jsonl", "3", "search", "chromium", "desktop", "通过"],
                ["d.jsonl", "6", "search", "chromium", "touch", "未通过"],
                ["e.jsonl", "8", "search", "firefox", "desktop", "通过"],
            ]
        )
        rows, metrics, jobs = rows_for("C", {ITEM: TASK}, histories, controls)
        self.assertEqual(metrics["initial"], 1)
        self.assertEqual(rows[0][9], ["11/吻合"])
        self.assertEqual(rows[0][11], ["6/吻合"])
        self.assertEqual(rows[0][13], ["search/c.jsonl:3/通过"])
        self.assertEqual(jobs["retry"], [ITEM])
        histories["C"][ITEM].append((19, observed()))
        after, metrics, jobs = rows_for("C", {ITEM: TASK}, histories, controls)
        self.assertEqual(after[0][3], [*rows[0][3], "19/吻合"])
        self.assertEqual(after[0][4], "旧能力断言")
        self.assertEqual(after[0][6], "复跑吻合")
        self.assertEqual(metrics["latest"]["复跑吻合"], 1)
        self.assertFalse(any(jobs.values()))

    def test_only_outstanding_failures_may_be_selected(self):
        missing = [(1, miss(failure="no-report"))]
        results = select(
            {
                "a": (missing, "n", "证据不足", "相同"),
                "b": (missing, "n", "证据不足", "相同"),
                "c": (missing, "m", "证据不足", "其他内核吻合"),
                "d": (missing + [(9, observed())], "p", "复跑吻合", "复跑吻合"),
                "e": (missing + [(8, miss())], "q", "断言待查", "另一组吻合"),
                "f": ([(4, miss())], "y", "旧能力断言", "相同"),
            }
        )
        self.assertEqual(results["all"], list("abcef"))
        self.assertEqual(results["divergent"], ["c"])
        self.assertEqual(results["missing"], list("abc"))
        self.assertEqual(results["sample"], ["a"])
        self.assertEqual(results["retry"], ["a", "c"])

    def test_private_selectors_and_incomplete_data_never_enter_checkout(self):
        with TemporaryDirectory() as tmp:
            options = SimpleNamespace(
                evidence=Path(tmp),
                out=Path(__file__).parent / "draft",
                retry_dir=Path(tmp) / "input",
                partial=True,
            )
            with self.assertRaisesRegex(ValueError, "pilot"):
                run(options)
            options.out, options.retry_dir = options.retry_dir, options.out
            with self.assertRaisesRegex(ValueError, "selectors"):
                run(options)
