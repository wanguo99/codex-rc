"""Offline checks for H100 evidence. No service, target, browser or network is started."""

from copy import deepcopy
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import FE, git, read_pins
from paired import CLIENTS
from plan_apply import ENTRIES, SCENARIOS, assembly, expected, verified
from plan_apply_fixture import INPUTS, METHODS, ORDER, TASK_WRITES, WRITES, change, install, positive

ROOT = Path(__file__).resolve().parents[1]


def sample(case):
    returning = case in ("immediate", "retry")
    controls = case in ("release", "lost")
    resume, goal, unsubscribe = ORDER
    trace = [resume, *([goal] * (12 if controls else 2)), unsubscribe]
    if returning:
        trace.append(resume)
    counts = dict.fromkeys(METHODS, 0)
    counts.update({k: trace.count(k) for k in ORDER})
    counts["thread/queue/list"] = 10 if controls else 2
    counts["config/read"] = 11 if controls else 3
    data = {"counts": counts, "trace": trace}
    if returning:
        data.update(front=1, searches=2 if case == "retry" else 1)
    if controls:
        data["savedChecks"] = 14
    return data


class PlanApplyBatches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.originals = {}
        for batch, files in INPUTS.items():
            version = read_pins(ROOT / f"integration/batches/{batch}.json")[FE]
            paths = ["rust_fixture.py", *("frontend_acceptance/" + name for name in files)]
            cls.originals[batch] = {name: git(ROOT, "show", f"{version}:scripts/{name}") for name in paths}

    def private_copy(self, batch):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        src = Path(scratch.name)
        (src / "scripts/frontend_acceptance").mkdir(parents=True)
        for name, raw in self.originals[batch].items():
            (src / "scripts" / name).write_bytes(raw)
        return src

    def test_exact_same_final_scripts_as_published_001_for_all_groups(self):
        reference = json.loads((ROOT / "docs/acceptance/001/plan-apply.json").read_bytes())
        differences = {k for k in INPUTS["001"] if INPUTS["001"][k] != INPUTS["007"][k]}
        self.assertEqual(differences, {"task_fixture_pair.py", "plan_return_pair.py"})
        for group in "ABCD":
            original, refreshed = self.private_copy("001"), self.private_copy("007")
            expected_changes = reference["groups"][group]["fixtures"].copy()
            self.assertEqual(install(original, group), expected_changes)
            if group in "AB":
                # For Python, 007 needs no edit to the active_catalog launcher.
                del expected_changes["task_fixture_pair.py"]
            self.assertEqual(install(refreshed, group, "007"), expected_changes)
            for name in self.originals["001"]:
                first = (original / "scripts" / name).read_bytes()
                second = (refreshed / "scripts" / name).read_bytes()
                self.assertEqual(first, second, (group, name))
                if name.endswith(".py"):
                    compile(second, name, "exec")

    def test_reject_mixed_inputs_before_any_rewrites(self):
        for batch, other in (("001", "007"), ("007", "001")):
            for launcher in ("plan_return_pair.py", "task_fixture_pair.py"):
                src = self.private_copy(batch)
                name = "frontend_acceptance/" + launcher
                mixed = dict(self.originals[batch])
                mixed[name] = self.originals[other][name]
                (src / "scripts" / name).write_bytes(mixed[name])
                with self.assertRaisesRegex(ValueError, "release inputs"):
                    install(src, "D", batch)
                for key, before in mixed.items():
                    self.assertEqual((src / "scripts" / key).read_bytes(), before)
        with self.assertRaises(ValueError):
            install(self.private_copy("007"), "A", "006")

    def test_only_the_selected_007_build_can_supply_each_group(self):
        root = ROOT / "docs/acceptance/007"
        public = json.loads((root / "matrix.json").read_bytes())
        version = json.loads((root / "versions.json").read_bytes())
        freeze = json.loads((root / "freeze.json").read_bytes())
        source = version, public["sources"], freeze
        groups = public["groups"]
        with (
            patch("paired.context", return_value=source) as context,
            patch("paired.checked_group", side_effect=lambda _, __, g: (None, groups[g])),
        ):
            pins, actual, programs = assembly("007", root, "ABCD")
            self.assertEqual(set(programs), set("ABCD"))
            self.assertEqual(actual["batch"], public["batch"])
            self.assertEqual(pins[FE], version["branches"][FE]["commit"])
            for key in ("run", "binarySha256", "frontendSha256"):
                prior = groups["D"]
                groups["D"] = prior | {key: "different"}
                with self.assertRaisesRegex(ValueError, "007 H100 assembly"):
                    assembly("007", root, "D")
                groups["D"] = prior
            context.return_value = version, public["sources"], freeze | {"snapshot": "different"}
            with self.assertRaisesRegex(ValueError, "007 H100 assembly"):
                assembly("007", root, "A")
            with self.assertRaises(ValueError):
                assembly("006", root, "C")


class PlanApplyTests(unittest.TestCase):
    def test_independent_flows_cover_different_outcomes(self):
        self.assertEqual(set(ENTRIES), {"clients", *SCENARIOS})
        self.assertIn("W19-457", expected("review"))
        self.assertNotIn("W19-455", expected("review"))
        self.assertNotIn("W19-458", expected("release"))
        self.assertIn("W19-458", expected("lost"))
        self.assertIn("W19-463", expected("immediate"))
        self.assertIn("W19-464", expected("retry"))
        for case in SCENARIOS:
            self.assertTrue(verified(case, expected(case), sample(case)))
            for other in set(SCENARIOS) - {case}:
                self.assertFalse(verified(case, expected(other), sample(case)))
        with self.assertRaises(ValueError):
            expected("clients")

    def test_missing_reordered_or_extra_labels(self):
        for case in SCENARIOS:
            labels = expected(case)
            for i in range(len(labels)):
                with self.subTest(case=case, removed=labels[i]):
                    self.assertFalse(verified(case, labels[:i] + labels[i + 1 :], sample(case)))
            self.assertFalse(verified(case, labels[::-1], sample(case)))
            self.assertFalse(verified(case, [*labels, "FE8.Rust.release"], sample(case)))

    def test_repeated_unsubscribe_premature_resume_and_unexpected_writes(self):
        resume, goal, unsubscribe = ORDER
        for case in SCENARIOS:
            for method in (*WRITES, resume, goal, unsubscribe):
                item = sample(case)
                item["counts"][method] += 1
                if method in ORDER:
                    item["trace"].append(method)
                self.assertFalse(verified(case, expected(case), item))
            item = sample(case)
            item["trace"][0:2] = reversed(item["trace"][0:2])
            self.assertFalse(verified(case, expected(case), item))

    def test_missing_or_out_of_scope_counters_are_rejected(self):
        for case in SCENARIOS:
            item = sample(case)
            item["counts"]["turn/start"] = False
            with self.assertRaises(ValueError):
                verified(case, expected(case), item)
            for extra in ({"note": "unexpected"}, {"trace": ["turn/start"]}):
                with self.assertRaises(ValueError):
                    verified(case, expected(case), sample(case) | extra)
            item = sample(case)
            del item["counts"]["thread/unsubscribe"]
            with self.assertRaises(ValueError):
                verified(case, expected(case), item)
        for key in ("front", "searches"):
            self.assertFalse(verified("retry", expected("retry"), sample("retry") | {key: 0}))
        self.assertFalse(verified("retry", expected("retry"), sample("retry") | {"searches": 1}))

    def test_review_only_reads_the_scoped_receipt(self):
        text = """  if (!python) {
    return
  }
  await trigger.waitFor()
  const op = scope.base + '/operations/' + encodeURIComponent(ids[0])
  check('FE8.review.peer', accepted, '只对本次隔离操作的同号未知回执执行人工核对')
  const peer = await page.context().request.post(op)
  check('W19-455', true)
})"""
        adjusted = positive(text, "review")
        self.assertIn("INT.apply.H071", adjusted)
        self.assertIn("INT.apply.sameUnknown", adjusted)
        self.assertIn("encodeURIComponent(ids[0])", adjusted)
        self.assertNotIn("request.post", adjusted)
        self.assertNotIn("W19-455", adjusted)
        self.assertNotIn("if (!python)", adjusted)
        with self.assertRaises(ValueError):
            positive(text.split("  const peer =")[0], "review")
        with self.assertRaises(ValueError):
            positive(text.replace("!python", "unexpected"), "review")

    def test_only_designated_post_on_the_selected_thread(self):
        self.assertIn("method === 'POST' && url === scope.path + '/plan-release'", TASK_WRITES)
        self.assertNotIn("/resume", TASK_WRITES)
        self.assertNotIn("/review", TASK_WRITES)
        for old in ("", "marker\nmarker"):
            with self.assertRaises(ValueError):
                change(old, "marker", "replacement")
        for case in SCENARIOS:
            self.assertNotIn("--narrow", ENTRIES[case])

    def test_native_count_and_trace_must_agree(self):
        data = sample("release")
        for key in ("config/read", "thread/queue/list", *ORDER):
            trial = deepcopy(data)
            trial["counts"][key] -= 1
            self.assertFalse(verified("release", expected("release"), trial))

    def test_lost_reply_is_separate_from_the_desktop_viewport(self):
        js = """  if (!python && !inspectOnly) {
    return
  }
  await trigger.waitFor()
    return response.json()
  const confirmed = await apply(current, narrow)
  if (narrow) {
    await verify()
  }"""
        adjusted = positive(js, "release")
        self.assertIn("INT.apply.H071", adjusted)
        self.assertIn("process.env.RC_APPLY_CASE === 'lost'", adjusted)
        self.assertIn("await apply(current, lost)", adjusted)
        self.assertIn("if (lost)", adjusted)
        self.assertNotIn("narrow", adjusted)
        self.assertIn("response.ok()", adjusted)
        with self.assertRaises(ValueError):
            positive(js.replace("  if (narrow) {", ""), "release")

    def test_only_approved_native_keys_and_methods_can_be_published(self):
        case = "review"
        allowed = sample(case)
        for value in (None, -1, 1.0, True):
            trial = deepcopy(allowed)
            trial["counts"]["config/read"] = value
            with self.assertRaises(ValueError):
                verified(case, expected(case), trial)
        trial = deepcopy(allowed)
        trial["counts"]["unknown"] = 0
        with self.assertRaises(ValueError):
            verified(case, expected(case), trial)

    def test_earlier_preflight_is_separate_from_h100_and_other_builds(self):
        base = ROOT / "docs/acceptance/001"
        batch = json.loads((base / "matrix.json").read_bytes())["batch"]
        profiles = set()
        for name in ("extended", "extended-touch", "extended-other"):
            for line in (base / f"{name}.jsonl").read_text().splitlines():
                prior = json.loads(line)
                if prior["case"] != "preflight":
                    continue
                self.assertEqual(prior["batch"], batch)
                self.assertTrue(prior["passed"])
                self.assertIn("FE11.H099.readonly", prior["checks"])
                self.assertTrue({"W19-452", "W19-457", "FE8.return.confirmed"}.isdisjoint(prior["checks"]))
                profiles.add((prior["group"], prior["engine"], prior["view"]))
        self.assertEqual(
            profiles,
            {
                (g, e, v)
                for g in "ABCD"
                for e in ("chromium", "firefox", "webkit")
                for v in ("desktop", "touch")
            },
        )
        for group in "CD":
            service = json.loads((base / f"service-{group}.json").read_bytes())
            self.assertEqual(service["batch"], batch)
            for backend in ("python", "rust"):
                paths = service["http"]["H100"][backend]["checked"]["200"]
                self.assertTrue({"plan_release", "release_scan"}.issubset(paths))
        previous = json.loads((ROOT / "integration/batches/005.json").read_bytes())
        current = json.loads((ROOT / "integration/batches/001.json").read_bytes())
        self.assertNotEqual(previous["feature/rust-rc-frontend"], current["feature/rust-rc-frontend"])

    def test_published_replay_has_independent_group_and_scenario_proof(self):
        for batch in ("001", "007"):
            with self.subTest(batch=batch):
                self.check_proof(batch)

    def check_proof(self, batch):
        base = ROOT / "docs/acceptance" / batch
        matrix = json.loads((base / "matrix.json").read_bytes())
        replay = json.loads((base / "plan-apply.json").read_bytes())
        self.assertEqual(
            replay["pins"], json.loads((ROOT / f"integration/batches/{batch}.json").read_bytes())
        )
        self.assertEqual(replay["batch"], matrix["batch"])
        self.assertEqual((replay["number"], replay["engine"], replay["view"]), (batch, "chromium", "desktop"))
        self.assertEqual(set(replay["groups"]), set("ABCD"))
        for group, record in replay["groups"].items():
            with self.subTest(group=group):
                for k in ("run", "frontendFiles", "frontendSha256", "binarySha256"):
                    self.assertEqual(record[k], matrix["groups"][group][k])
                fixtures = {
                    "single_target.py",
                    "task_fixture_pair.py",
                    "plan_return_pair.py",
                    "plan_return_pair.mjs",
                    "plan_release_pair.mjs",
                    "plan_review_pair.mjs",
                }
                if group in "CD":
                    fixtures.update(("task_fixture_pair.mjs", "plan_release_pair.py", "plan_review_pair.py"))
                elif batch == "007":
                    fixtures.remove("task_fixture_pair.py")
                self.assertEqual(set(record["fixtures"]), fixtures)
                for value in [*record["fixtures"].values(), *replay["tools"].values()]:
                    self.assertRegex(value, r"^[a-f0-9]{64}$")
                cases = record["cases"]
                self.assertEqual([r["case"] for r in cases], ["clients", *SCENARIOS])
                self.assertTrue(CLIENTS.issubset(cases[0]["checks"]))
                for row in cases:
                    fields = {"case", "assets", "browser", "passed", "exit", "checks"}
                    if row["case"] != "clients":
                        fields.add("native")
                    self.assertEqual(set(row), fields)
                    self.assertTrue(row["passed"] and row["assets"] and row["exit"] == 0)
                    self.assertRegex(row["browser"], r"^[0-9.]+$")
                    if row["case"] != "clients":
                        self.assertTrue(verified(row["case"], row["checks"], row["native"]))

    def test_published_receipts_and_native_totals(self):
        for batch in ("001", "007"):
            with self.subTest(batch=batch):
                self.check_totals(batch)

    def check_totals(self, batch):
        replay = json.loads((ROOT / f"docs/acceptance/{batch}/plan-apply.json").read_bytes())
        receipts = Counter()
        native = Counter()
        for group, record in replay["groups"].items():
            for row in record["cases"]:
                case = row["case"]
                if case == "clients":
                    continue
                with self.subTest(group=group, case=case):
                    checks = row["checks"]
                    receipts["confirmed"] += checks.count("W19-452") + checks.count("FE8.return.confirmed")
                    receipts["rejected"] += checks.count("W19-454")
                    receipts["unknown"] += checks.count("FE8.review.unknown")
                    counts = row["native"]["counts"]
                    native.update(counts)
                    queue, config = {
                        "immediate": (2, 3),
                        "retry": (2, 3),
                        "release": (10, 11),
                        "lost": (10, 11),
                        "review": (2, 4),
                    }[case]
                    self.assertEqual((counts["thread/queue/list"], counts["config/read"]), (queue, config))
        self.assertEqual(receipts, {"confirmed": 16, "rejected": 8, "unknown": 4})
        self.assertEqual(native["thread/unsubscribe"], 20)
        self.assertEqual(native["thread/resume"], 28)
        self.assertEqual(native["thread/goal/get"], 120)
        self.assertFalse(any(native[method] for method in WRITES))


if __name__ == "__main__":
    unittest.main()
