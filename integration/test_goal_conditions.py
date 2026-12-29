"""Exercise FE8 inference boundaries with synthetic reports, without running the product."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

import goal_conditions as gc


def fail(stage="FE8.H088.goal", line=108, failure="timeout", reason="capture"):
    return dict(status="failed", stage=stage, sourceLine=line, failure=failure, reason=reason)


class GoalConditions(unittest.TestCase):
    def test_implicit_case_is_not_generic_goal_creation(self):
        plan = SimpleNamespace(entry="goal_plan_pair", view="touch")
        self.assertEqual(
            gc.condition("goal_plan_pair-narrow-rust-webkit", plan), ("goal_plan/paused", "webkit", "touch")
        )
        self.assertEqual(gc.RULES["goal_plan/paused"].current, "goal-adopt-paused")
        for name in (
            "goal_plan_pair-rust-webkit",
            "goal_plan_pair-case-start-narrow-rust-webkit",
            "goal_plan_pair-narrow-python-webkit",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                gc.condition(name, plan)
        attach = SimpleNamespace(entry="goal_attachment_pair", view="desktop")
        self.assertEqual(gc.condition("goal_attachment_pair-rust-firefox", attach)[0], "goal_attachment/file")

    def test_permission_and_mode_versions_are_not_mutually_substitutable(self):
        case = SimpleNamespace(entry="goal_limits_pair", view="desktop")
        for arg in ("manual", "permission", "proposal"):
            key, _, _ = gc.condition(f"goal_limits_pair-case-{arg}-rust-chromium", case)
            self.assertEqual(key, f"goal_limits/{arg}")
            self.assertEqual(key in gc.SEEDS, arg != "manual")
            self.assertFalse(gc.RULES[key].current)
        self.assertEqual(gc.RULES["goal_limits/permission"].nearby, "")
        self.assertNotIn("preflight", gc.RULES["goal_preflight"].nearby.split())

    def test_plan_then_goal_then_old_wait(self):
        rule = gc.RULES["goal_switch"]
        self.assertEqual(gc.classify(rule, fail()), "候选旧等待·目标不可用")
        self.assertEqual(gc.classify(rule, fail("FE8.H088.plan", 86)), "目标入口或等待读取待核")
        for row in (
            fail("FE8.H088.plan", 108),
            fail(line=86),
            fail(failure="exception"),
            fail("FE8.H088.goal", None),
            fail("FE8.thread", 108),
        ):
            self.assertEqual(gc.classify(rule, row), "其他待查")
        self.assertEqual(gc.classify(gc.RULES["planning"], fail()), "其他待查")

    def test_h088_response_assertion_must_be_reviewed(self):
        rule = gc.RULES["goal_launch"]
        for marker in gc.TARGET:
            self.assertEqual(gc.classify(rule, fail(marker, 35, "assertion")), "详情响应复合断言待核")
        self.assertEqual(gc.classify(rule, fail(gc.GOAL, 35, "assertion")), "旧分支复合断言待核")
        self.assertEqual(
            gc.classify(rule, fail(failure="invalid-report", reason="invalid-report")), "证据不足"
        )
        self.assertEqual(
            gc.classify(rule, fail(failure="different-oracle", reason="different-oracle")), "历史记录差异"
        )

    def test_configuration_and_empty_proposal_have_different_predecessors(self):
        cfg = gc.RULES["plan_settings/workspace"]
        self.assertEqual(gc.classify(cfg, fail("FE8.H071.lazy", 63)), "候选旧等待·配置重试")
        self.assertEqual(gc.classify(cfg, fail("FE8.H088.plan", 63)), "其他待查")
        self.assertEqual(
            gc.classify(gc.RULES["plan_release"], fail("FE8.H088.plan", 29)), "候选旧等待·配置重试"
        )
        draft = gc.RULES["goal_draft/recovery"]
        self.assertEqual(gc.classify(draft, fail("FE8.H088.plan", 9)), "候选旧等待·无方案")
        self.assertEqual(gc.classify(draft, fail("FE8.H088.goal", 9)), "其他待查")

    def test_failed_control_has_no_passed_tags(self):
        case = "goal-usage"
        record = dict(case=case, passed=True, checks=gc.CONTROLS[case].split())
        with self.assertRaises(ValueError):
            gc.reference("x", 1, record)
        record["checks"] += sorted(gc.TARGET)
        self.assertEqual(gc.reference("x", 2, record), "x:2/通过")
        record.update(passed=False, failure="unlisted text", line=35)
        self.assertEqual(gc.reference("x", 3, record), "x:3/未通过/35")
        record.update(failure="W19-700")
        self.assertEqual(gc.reference("x", 4, record), "x:4/未通过/W19-700/35")

    def test_no_engine_or_view_fallback_preserves_all_controls(self):
        key = ("goal-usage", "chromium", "desktop")
        groups = {g: [(g in "BD", "abc")] for g in "ABCD"}
        groups["C"].append((True, "retry"))
        index = {key: groups}
        self.assertEqual(gc.verdicts(*key, index), ["未通过", "通过", "混合", "通过"])
        self.assertEqual(gc.verdicts("goal-usage", "webkit", "desktop", index), ["无该配置实测"] * 4)
        self.assertEqual(gc.verdicts("goal-usage", "chromium", "touch", index), ["无该配置实测"] * 4)
        self.assertEqual(gc.verdicts("", "chromium", "desktop", index), ["无同条件场景"] * 4)

    def test_attach_all_attempts_and_do_not_erase_initial_failure(self):
        name = "goal_switch_pair-rust-chromium"
        selection = {name: ("goal_switch", "chromium", "desktop")}
        hist = {
            "C": {name: [(3, fail()), (81, fail("FE8.H088.plan", 73)), (409, dict(status="observed"))]},
            "D": {name: [(20, fail("FE8.H088.goal", 35, "assertion"))]},
        }
        rows, counts = gc.series_rows(hist, selection)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][2], "profiles.tsv:2")
        self.assertEqual(len(rows[0][-1]), 3)
        self.assertEqual(rows[0][-2][1], "81/capture/timeout/FE8.H088.plan/73")
        self.assertEqual(counts["C"]["first"], {"候选旧等待·目标不可用": 1})
        self.assertEqual(counts["C"]["latest"], {"符合历史预期": 1})
        self.assertEqual(counts["D"]["latest"], {"详情响应复合断言待核": 1})

    def test_output_is_fresh_or_read_only(self):
        with self.assertRaises(ValueError):
            gc.build(Path("only-c"))
        with (
            TemporaryDirectory() as base,
            patch.object(gc, "build", return_value={"sample.tsv": b"sample\n"}),
        ):
            dest = Path(base).resolve() / "output"
            gc.run(dest)
            with self.assertRaises(ValueError):
                gc.run(dest)
            (dest / "README.md").write_text("description")
            gc.run(dest, check=True)
            (dest / "sample.tsv").write_bytes(b"changed\n")
            with self.assertRaises(ValueError):
                gc.run(dest, check=True)
            self.assertEqual((dest / "sample.tsv").read_bytes(), b"changed\n")


if __name__ == "__main__":
    unittest.main()
