"""Private replay can attribute multiple shared loops without changing the originals."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

import case_assertions as cases
from fixtures import recovery_callbacks
from matrix import HISTORY, ROOT


class GroupTests(TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.lab = Path(private.name)
        self.tests = self.lab / "tests"
        self.tests.mkdir()
        (self.lab / "tools").mkdir()
        (self.lab / "tools/observe.mjs").touch()
        self.site = self.tests / "fixture.test.mjs"
        self.original = "assert.equal(1 + 1, result)"
        self.site.write_text(
            "import assert from 'node:assert/strict'\nconst result = 2\n" + self.original + "\n"
        )
        self.source = self.lab / "source"
        (self.source / "case_groups").mkdir(parents=True)
        for path in ("case-probes.mjs", "case_groups/check.mjs"):
            shutil.copyfile(cases.HERE / path, self.source / path)
        self.groups = {"": ({}, cases.CASES)}
        for name, key in [("first", "W08-001"), ("second", "W08-002")]:
            self.groups[name] = {"fixture": {3: ("assert.equal", "result(result)")}}, {key}
            (self.source / f"case_groups/{name}.mjs").write_text(
                "import {check} from './check.mjs'\n"
                "export function result(value) {\n"
                f"  const id = '{key}'\n"
                "  check(id, value, 2)\n"
                "}\n"
            )
        self.enterContext(patch.object(cases, "HERE", self.source))
        self.enterContext(patch.object(cases, "groups", return_value=self.groups))

    def test_two_named_helpers_on_one_line(self):
        changes = cases.add_cases(self.tests)
        self.assertEqual(changes, {"tests/fixture.test.mjs": [3]})
        actual = self.site.read_text().splitlines()[2]
        self.assertEqual(cases.strip_case(HISTORY + self.site.name, 3, actual), self.original)
        self.assertEqual(cases.strip_case(HISTORY + self.site.name, 4, actual), actual)
        subprocess.run(["node", self.site], check=True, capture_output=True)
        log = self.lab / "cases.jsonl"
        rows = [json.loads(s) for s in log.read_text().splitlines()]
        self.assertEqual(
            rows,
            [
                {"id": "W08-001", "line": 4, "group": "first"},
                {"id": "W08-002", "line": 4, "group": "second"},
            ],
        )
        meta = {"suite": "history", "cases": changes}
        found = {}
        cases.read_cases(self.lab, meta, found)
        self.assertEqual(
            found["W08-002"], {(self.lab.name, "scripts/frontend_acceptance/case_groups/second.mjs:4")}
        )
        for change in ({"group": "missing"}, {"group": "second"}, {"line": 3}, {"line": True}):
            with self.subTest(change=change):
                log.write_text(json.dumps(rows[0] | change))
                with self.assertRaises(ValueError):
                    cases.read_cases(self.lab, meta, {})
        log.write_text(json.dumps(rows[0]))
        (self.lab / "tools/case_groups/check.mjs").write_text("")
        with self.assertRaisesRegex(ValueError, "Check changed"):
            cases.read_cases(self.lab, meta, {})

    def test_sync_callback_reports_before_return_and_propagates_failure(self):
        self.site.write_text(
            "import assert from 'node:assert/strict'\nfunction run(result){\n"
            + self.original
            + "\n}\nrun(2)\n"
        )
        for name in ("first", "second"):
            self.groups[name][0]["fixture"][3] = ("assert.equal", "result(result)", "sync")
        self.verify_success_and_failure()

    def test_default_mode_awaits_an_async_result_and_propagates_failure(self):
        helper = self.source / "case_groups/second.mjs"
        helper.write_text(
            helper.read_text()
            .replace("export function", "export async function")
            .replace("check(id, value, 2)", "check(id, await Promise.resolve(value), 2)")
        )
        self.verify_success_and_failure()

    def verify_success_and_failure(self):
        cases.add_cases(self.tests)
        actual = self.site.read_text().splitlines()[2]
        self.assertEqual(cases.strip_case(HISTORY + self.site.name, 3, actual), self.original)
        subprocess.run(["node", self.site], check=True, capture_output=True)
        log = self.lab / "cases.jsonl"
        self.assertEqual([json.loads(s)["id"] for s in log.read_text().splitlines()], ["W08-001", "W08-002"])
        log.write_text("")
        self.site.write_text(
            self.site.read_text().replace("detail_second.result(result)", "detail_second.result(3)")
        )
        result = subprocess.run(["node", self.site], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"W08-002", result.stderr)
        self.assertEqual(json.loads(log.read_text())["id"], "W08-001")

    def test_sync_mode_rejects_an_unawaited_helper(self):
        self.groups["first"][0]["fixture"][3] = ("assert.equal", "result(result)", "sync")
        helper = self.source / "case_groups/first.mjs"
        helper.write_text(helper.read_text().replace("export function", "export async function"))
        cases.add_cases(self.tests)
        result = subprocess.run(["node", self.site], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Expected synchronous case", result.stderr)

    def test_guard_before_replay(self):
        self.site.write_text("one\ntwo\nother\n")
        with self.assertRaisesRegex(ValueError, "Review fixture:3"):
            cases.add_cases(self.tests)


class RefreshSchedule(TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tests = self.lab / "tests"
        self.tests.mkdir()
        (self.lab / "tools").mkdir()
        (self.lab / "tools/observe.mjs").touch()
        self.name = "proof-late-sync"
        self.path = self.tests / (self.name + ".test.mjs")
        self.original = (ROOT / HISTORY / self.path.name).read_text()
        self.path.write_text(self.original)
        group = "early_proof"
        sites, keys = cases.groups()[group]
        self.enterContext(
            patch.object(
                cases, "groups", return_value={"": ({}, set()), group: ({self.name: sites[self.name]}, keys)}
            )
        )

    def test_original_schedule_awaits_the_extra_poll_and_preserves_every_assertion(self):
        cases.add_cases(self.tests)
        after = self.path.read_text().splitlines()
        result = subprocess.run(["node", "--check", self.path], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(after[273].endswith("', async () => {"))
        self.assertIn("await detail_early_proof.newTask(event,fire,flush,poll,due)", after[320])
        before = self.original.splitlines()
        self.assertEqual(len(after), len(before) + 1)
        after[273] = after[273].replace("async ()", "()")
        self.assertEqual(
            [cases.strip_case(HISTORY + self.path.name, n, line) for n, line in enumerate(after[:-1], 1)],
            before,
        )

    def test_extracted_runtime_keeps_its_async_fixture_intact(self):
        runtime = recovery_callbacks(self.original, True, True, True)
        self.path.write_text(runtime)
        cases.add_cases(self.tests)
        after = self.path.read_text().splitlines()
        self.assertEqual(after[273:275], runtime.splitlines()[273:275])
        self.assertTrue(after[273].endswith("async (t) => {"))
        self.assertTrue(after[274].endswith("await fixture(t)"))
        self.assertIn("await detail_early_proof.newTask", after[320])
        subprocess.run(["node", "--check", self.path], check=True, capture_output=True)

    def test_only_the_two_reviewed_callbacks_can_receive_the_async_probe(self):
        for index in (273, 274, 320, 321):
            lines = self.original.splitlines()
            lines[index] += " // changed"
            with self.subTest(line=index + 1), self.assertRaisesRegex(ValueError, "W22-124"):
                cases._schedule_callback(lines)

    def test_frozen_old_recipe_reproduces_the_module_failure(self):
        cases.add_cases(self.tests, archived="sync")
        self.assertEqual(self.path.read_text().splitlines()[273], self.original.splitlines()[273])
        result = subprocess.run(["node", "--check", self.path], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("proof-late-sync.test.mjs:321", result.stderr)
        self.assertIn("SyntaxError", result.stderr)

    def test_original_read_really_waits_for_abort_and_rejects_duplicate_cancellation(self):
        lines = self.original.splitlines()
        cases._pending_read(lines)
        script = (
            """
        const assert = require('node:assert/strict')
        const calls = []
        const scope = { abort: (...args) => calls.push(['abort', ...args]) }
        function fixture() { return { context: { refreshScope: scope } } }
        """
            + lines[168]
            + """
        holdRead()
        assert.deepEqual(calls, [])
        scope.abort()
        assert.deepEqual(calls, [['abort']])
        assert.throws(() => scope.abort(), /Repeated abort/)
        """
        )
        subprocess.run(["node", "-e", script], check=True, capture_output=True)

    def test_only_the_original_scope_can_be_adapted(self):
        runtime = recovery_callbacks(self.original, True, True, True).splitlines()
        before = runtime.copy()
        cases._pending_read(runtime)
        self.assertEqual(runtime, before)
        for index in (72, 168):
            lines = self.original.splitlines()
            lines[index] = ""
            with self.subTest(line=index + 1), self.assertRaisesRegex(ValueError, "W22-090"):
                cases._pending_read(lines)
        with self.assertRaisesRegex(ValueError, "Unknown case generator"):
            cases.add_cases(self.tests, archived="unknown")


class RegistryTests(TestCase):
    def test_every_probe_call_has_an_archivable_line(self):
        # The browser logs the caller's line. Catch inline calls such as
        # "else check(...)" before running the full browser matrix.
        for group in cases.groups():
            path = cases.filename(group)
            with self.subTest(path=path):
                lines = (cases.HERE / path).read_text().splitlines()
                calls = {
                    n
                    for n, line in enumerate(lines, 1)
                    if re.search(r"(?<![.\w])check\(", line) and not line.startswith("function check(")
                }
                self.assertEqual(calls, set(cases.allowed_lines(cases.HERE, group)))

    def test_unpaired_and_duplicate_groups(self):
        with tempfile.TemporaryDirectory() as path, patch.object(cases, "HERE", Path(path)):
            cases.groups.cache_clear()
            self.addCleanup(cases.groups.cache_clear)
            folder = Path(path) / "case_groups"
            folder.mkdir()
            (folder / "sample.py").touch()
            with self.assertRaisesRegex(ValueError, "Unpaired"):
                cases.groups()
            (folder / "sample.mjs").touch()
            module = SimpleNamespace(SITES=cases.SITES, CASES=cases.CASES)
            with patch.object(cases, "import_module", return_value=module):
                with self.assertRaisesRegex(ValueError, "Duplicate cases"):
                    cases.groups()


if __name__ == "__main__":
    main()
