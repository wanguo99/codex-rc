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
from matrix import HISTORY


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

    def test_guard_before_replay(self):
        self.site.write_text("one\ntwo\nother\n")
        with self.assertRaisesRegex(ValueError, "Review fixture:3"):
            cases.add_cases(self.tests)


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
