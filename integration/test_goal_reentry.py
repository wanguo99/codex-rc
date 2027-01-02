"""Check re-entry evidence without touching a service or a browser."""

import json
from hashlib import sha256
from pathlib import Path
import unittest

from current_goals import EDITING, PREFIX, check_goals
from goal_reentry import CONTROL, decode
from goal_reentry_fixture import DETAIL, END, NATIVE, SCENARIO, START, WRITES, replace_probe
from paired import CLIENTS

ROOT = Path(__file__).resolve().parents[1]


def sequence(original, content="proposal"):
    labels = [*PREFIX, *EDITING, "INT.reentry.distinct", "INT.reentry.denied"]
    if original:
        labels += [
            "INT.reentry.retained",
            "INT.reentry.during.1.1.1.1.0.0.1",
            "FE8.limits.restored.permission",
            "INT.reentry.live.1.1.1.0.0.0.1",
        ]
    else:
        labels += ["INT.reentry.dismissed", "INT.reentry.during.0.0.0.0.0.0.0"]
    return labels + [
        "INT.reentry.restored",
        "INT.reentry.after.1.0.0.0.0.0.0",
        "INT.reentry.noAutomaticGoal",
        "INT.reentry.sameRow",
        "FE8.H088.plan",
        "FE8.H088.goal",
        "INT.reentry.sameProposal",
        "INT.reentry.value." + content,
        f"INT.reentry.opened.1.1.1.0.0.0.{int(content == 'edit')}",
        "FE8.intents",
        "FE3.account.scope",
    ]


class ReentryTests(unittest.TestCase):
    def test_original_007_attempts_and_each_retry_are_separate(self):
        folder = ROOT / "docs/acceptance/007"
        data = json.loads((folder / "goal-reentry.json").read_bytes())
        matrix = json.loads((folder / "matrix.json").read_bytes())
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["pins"], {n: b["commit"] for n, b in matrix["branches"].items()})
        self.assertEqual((data["number"], data["engine"], data["view"]), ("007", "chromium", "desktop"))
        stages = {
            "preview": "ABCD",
            "details": "ABCD",
            "details-r1": "C",
            "details-r2": "D",
            "details-r3": "D",
            "preview-r1": "C",
            "preview-r2": "D",
            "preview-r3": "CD",
        }
        self.assertEqual([item["phase"] for item in data["attempts"]], list(stages))
        tools = ("goal_reentry.py", "goal_reentry_fixture.py", "paired.py", "current_goals.py")
        expected = {p: sha256((ROOT / "integration" / p).read_bytes()).hexdigest() for p in tools}
        fixtures = {}
        for item in data["attempts"]:
            phase = item["phase"]
            self.assertEqual(item["tools"], expected)
            details = phase.startswith("details")
            self.assertEqual("".join(sorted(item["groups"])), stages[phase])
            for group, proof in item["groups"].items():
                with self.subTest(phase=phase, group=group):
                    for key in ("run", "binarySha256", "frontendSha256", "frontendFiles"):
                        self.assertEqual(proof[key], matrix["groups"][group][key])
                    initial = fixtures.setdefault((details, group), proof["fixtures"])
                    self.assertEqual(initial, proof["fixtures"])
                    cases = proof["cases"]
                    names = ["clients", DETAIL] if details else ["clients", CONTROL, SCENARIO]
                    self.assertEqual([r["case"] for r in cases], names)
                    self.assertTrue(CLIENTS.issubset(cases[0]["checks"]))
                    if not details:
                        self.assertTrue(check_goals(CONTROL, cases[1]["checks"]))
                    for control in cases[:-1]:
                        self.assertTrue(control["passed"] and control["assets"] and control["exit"] == 0)
                    row = cases[-1]
                    if group == "C" and phase != "details-r1":
                        self.check_failure(row, "timeout", 152)
                    elif group == "D" and phase == "details":
                        self.check_failure(row, "assertion", 35)
                    elif group == "D" and phase in ("preview", "preview-r2", "details-r2"):
                        self.assertEqual(
                            row,
                            dict(
                                case=names[-1],
                                assets=False,
                                checks=[],
                                exit=1,
                                failure="unverified",
                                passed=False,
                            ),
                        )
                    else:
                        self.assertTrue(row["passed"] and row["assets"] and row["exit"] == 0)
                        obs = decode(row["checks"], group, row["native"], details=details)
                        self.assertEqual(row["observed"], obs)
                        self.assertEqual(obs["value"], "absent" if details else "proposal")
                        self.assertEqual(obs["opened"]["draftInDOM"], 0)

    def check_failure(self, row, kind, line):
        self.assertTrue(row["assets"] and not row["passed"] and row["exit"] == 1)
        self.assertEqual((row["failure"], row["kind"], row["line"]), ("INT.reentry.denied", kind, line))
        checks = [*PREFIX, *EDITING, "INT.reentry.distinct"]
        if kind == "timeout":
            checks.append("INT.reentry.denied")
        self.assertEqual(row["checks"], checks)
        self.assertNotIn("native", row)
        self.assertNotIn("observed", row)

    def setUp(self):
        self.counts = {"thread/goal/get": 2, "thread/resume": 1, **dict.fromkeys(WRITES, 0)}

    def test_same_scope_and_explicit_content(self):
        for group in "ABCD":
            for value in ("edit", "proposal", "empty", "other"):
                original = group in "AC"
                result = decode(sequence(original, value), group, self.counts)
                self.assertEqual(result["value"], value)
                self.assertEqual(result["during"]["editor"], int(original))
                self.assertEqual("live" in result, original)
                self.assertEqual(result["opened"]["draftInDOM"], int(value == "edit"))

    def test_missing_wrong_or_skipped_observations(self):
        valid = sequence(False)
        for idx in range(len(valid)):
            with self.subTest(idx=idx), self.assertRaises(ValueError):
                decode(valid[:idx] + valid[idx + 1 :], "D", self.counts)
        for invalid in (sequence(True), sequence(False, "unverified"), [*valid, "another"]):
            with self.assertRaises(ValueError):
                decode(invalid, "B", self.counts)

    def test_observations_keep_warning_and_scoped_errors_separate(self):
        labels = sequence(True)
        index = labels.index("INT.reentry.during.1.1.1.1.0.0.1")
        labels[index] = "INT.reentry.during.1.1.1.1.2.3.1"
        state = decode(labels, "A", self.counts)["during"]
        self.assertEqual((state["warning"], state["dialogErrors"], state["pageErrors"]), (1, 2, 3))
        for invalid in ("1.1.1.1.0.0", "1.2.1.1.0.0.1", "1.0.1.1.0.0.1", "1.1.1.1.0.0.private"):
            labels[index] = "INT.reentry.during." + invalid
            with self.assertRaises(ValueError):
                decode(labels, "A", self.counts)

    def test_direct_details_are_independent_of_preview_and_keep_the_same_scope(self):
        for group in "ABCD":
            labels = sequence(group in "AC")
            start = labels.index("INT.reentry.sameRow") + 1
            labels[start:-2] = [
                "FE8.H088.goal",
                "INT.reentry.sameDetails",
                "INT.reentry.value.absent",
                "INT.reentry.opened.1.1.0.0.0.0.0",
            ]
            result = decode(labels, group, self.counts, details=True)
            self.assertEqual(result["value"], "absent")
            self.assertEqual(result["opened"]["editor"], 0)
            with self.assertRaises(ValueError):
                decode(labels, group, self.counts)
            with self.assertRaises(ValueError):
                decode(sequence(group in "AC"), group, self.counts, details=True)

    def test_wrong_read_counts_and_native_effects(self):
        for k, value in (
            ("thread/goal/get", 1),
            ("thread/goal/get", 3),
            ("thread/resume", -1),
            ("turn/start", True),
            *((w, 1) for w in WRITES),
        ):
            with self.subTest(key=k, value=value), self.assertRaises(ValueError):
                decode(sequence(False), "D", self.counts | {k: value})
        with self.assertRaises(ValueError):
            decode(sequence(False), "D", {})

    def test_patch_requires_the_exact_management_scenario(self):
        data = "prefix\n" + START + "\nold assertion\n" + END + "\nsuffix"
        body = replace_probe(data)
        self.assertTrue(body.startswith("prefix\n"))
        self.assertTrue(body.endswith("\nsuffix"))
        self.assertNotIn("old assertion", body)
        self.assertLess(body.index("page.unroute"), body.index("'连接管理'"))
        self.assertLess(body.index("await restore("), body.index("'关闭任务目标'"))
        self.assertNotIn("requestSubmit()", body)
        self.assertNotIn("manageable = true", body)
        self.assertNotIn("setTimeout", body)
        alternate = replace_probe(data, details=True)
        self.assertIn("之前编辑的目标草稿", alternate)
        self.assertIn("当前会话更多操作", alternate)
        self.assertNotIn("const nextPlan =", alternate)
        self.assertNotIn("input.fill", alternate)
        for changed in (data * 2, data.replace(END, ""), END + START):
            with self.assertRaises(ValueError):
                replace_probe(changed)

    def test_one_read_control_remains_separate_from_reentry(self):
        parts = NATIVE.split("            return\n")
        self.assertEqual(len(parts), 2)
        self.assertIn('if self.sequence != CASES["permission"]:', parts[0])
        self.assertIn('assert self.calls("thread/goal/get") == [THREAD]\n', parts[0])
        self.assertIn('assert self.calls("thread/goal/get") == [THREAD] * 2', parts[1])

    def test_published_attempts_are_complete_and_bound_to_the_matrix(self):
        for number, receipt, groups in (("001", "matrix", "ABCD"), ("006", "increment", "D")):
            base = ROOT / "docs/acceptance" / number
            data = json.loads((base / "goal-reentry.json").read_bytes())
            matrix = json.loads((base / f"{receipt}.json").read_bytes())
            pins = json.loads((ROOT / "integration/batches" / f"{number}.json").read_bytes())
            self.assertEqual((data["batch"], data["pins"]), (matrix["batch"], pins))
            self.assertEqual((data["number"], data["engine"], data["view"]), (number, "chromium", "desktop"))
            phases = ["initial", "preview", "details"] if number == "001" else ["preview", "details"]
            self.assertEqual([attempt["phase"] for attempt in data["attempts"]], phases)
            for attempt in data["attempts"]:
                phase = attempt["phase"]
                details = phase == "details"
                expected = ["clients", DETAIL] if details else ["clients", CONTROL, SCENARIO]
                self.assertEqual(
                    set(attempt["tools"]),
                    {
                        "goal_reentry.py",
                        "goal_reentry_fixture.py",
                        "paired.py",
                        "current_goals.py",
                    },
                )
                self.assertEqual(set(attempt["groups"]), set("AB" if phase == "initial" else groups))
                for group, proof in attempt["groups"].items():
                    with self.subTest(batch=number, phase=phase, group=group):
                        self.assertEqual(
                            set(proof["fixtures"]), {"goal_limits_pair.mjs", "goal_limits_pair.py"}
                        )
                        for key in ("run", "binarySha256", "frontendSha256", "frontendFiles"):
                            self.assertEqual(proof[key], matrix["groups"][group][key])
                        for sha in (*proof["fixtures"].values(), *attempt["tools"].values()):
                            self.assertRegex(sha, r"^[a-f0-9]{64}$")
                        cases = proof["cases"]
                        self.assertEqual([r["case"] for r in cases], expected)
                        self.assertTrue(CLIENTS.issubset(cases[0]["checks"]))
                        for row in cases:
                            failed = phase == "initial" and row["case"] == CONTROL
                            self.assertEqual(row["passed"], not failed)
                            self.assertEqual(row["exit"], int(failed))
                            self.assertTrue(row["assets"])
                            if failed:
                                self.assertEqual(row["failure"], "unverified")
                                self.assertNotIn("native", row)
                            if row["case"] == CONTROL:
                                self.assertTrue(check_goals(CONTROL, row["checks"]))
                        obs = cases[-1]
                        decoded = decode(obs["checks"], group, obs["native"], details=details)
                        self.assertEqual(obs["observed"], decoded)


if __name__ == "__main__":
    unittest.main()
