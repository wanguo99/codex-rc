"""Preserve the one known module-level failure without relaxing ordinary TAP checks."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_coverage_runs as audit


def passed(no, name):
    return f"""# Subtest: {name}
ok {no} - {name}
  ---
  duration_ms: 1
  type: 'test'
  ...
"""


class FailedModule(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = self.folder / "tests" / audit.MODULE
        self.source.parent.mkdir()
        self.source.write_text("// Stand-in for the reviewed historical input\n")
        self.enterContext(patch.object(audit, "MODULE_SOURCE", sha256(self.source.read_bytes()).hexdigest()))
        self.files = ["before.test.mjs", audit.MODULE, "after.test.mjs"]
        self.sites = self.enterContext(patch.object(audit, "registrations"))
        self.sites.return_value = [{"entry": self.files[n]} for n in (0, 0, 2)]
        self.meta = dict(suite="history", node="v22.23.5", exitCode=1, cases={"a": 1}, probes={"b": 2})
        self.path = self.folder / "output.log"
        self.diagnostic = rf"""# {self.source.as_uri()}:321
#   ]); await detail_early_proof.newTask(event,fire,flush,poll,due)
#       ^^^^^
# SyntaxError: Unexpected reserved word
#     at compileSourceTextModule (node:internal/modules/esm/utils:346:16)
#     at ModuleLoader.moduleStrategy (node:internal/modules/esm/translators:110:18)
#     at \#translate (node:internal/modules/esm/loader:559:20)
#     at afterLoad (node:internal/modules/esm/loader:612:29)
#     at ModuleLoader.loadAndTranslate (node:internal/modules/esm/loader:617:12)
#     at \#createModuleJob (node:internal/modules/esm/loader:640:36)
#     at \#getJobFromResolveResult (node:internal/modules/esm/loader:353:34)
#     at ModuleLoader.getModuleJobForImport (node:internal/modules/esm/loader:321:41)
#     at async onImport.tracePromise.__proto__ (node:internal/modules/esm/loader:680:25)
# Node.js v22.23.5
# Subtest: {self.source}
not ok 2 - {self.source}
  ---
  duration_ms: 354.954323
  type: 'test'
  location: '{self.source}:1:1'
  failureType: 'testCodeFailure'
  exitCode: 1
  signal: ~
  error: 'test failed'
  code: 'ERR_TEST_FAILURE'
  ...
"""
        self.log = "TAP version 13\n" + passed(1, "alpha") + passed(2, "beta") + self.diagnostic
        self.log += (
            passed(4, "delta")
            + """1..4
# tests 4
# suites 0
# pass 3
# fail 1
# cancelled 0
# skipped 0
# todo 0
# duration_ms 1234
"""
        )

    def parse(self, text, **updates):
        self.path.write_text(text)
        return audit.outcomes(self.folder, self.meta | updates, self.files)

    def test_preserves_failed_file_and_both_ordinals(self):
        with self.assertRaisesRegex(ValueError, "Unexpected result #3"):
            audit.tap(self.log)
        result = self.parse(self.log)
        self.sites.assert_called_once_with(self.folder, ["alpha", "beta", "delta"], self.files[::2])
        self.assertEqual(self.log, self.path.read_text())
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["totals"]["tests"], 4)
        self.assertEqual(result["totals"]["fail"], 1)
        (error,) = result["exceptions"]
        self.assertEqual((error["no"], error["moduleNo"], error["status"]), (3, 2, "fail"))
        self.assertEqual(error["entry"], audit.MODULE)
        self.assertEqual(error["stop"], audit.HISTORY + audit.MODULE + ":321:7")
        self.assertEqual(error["error"], "SyntaxError")
        self.assertNotIn("registration", error)
        self.assertEqual(self.log.splitlines()[error["outputLine"] - 1], f"not ok 2 - {self.source}")
        self.assertNotIn(str(self.folder), json.dumps(result))

    def test_rejects_different_or_incomplete_output(self):
        for old, new in [
            ("TAP version 13", ""),
            (self.diagnostic, ""),
            (self.diagnostic, self.diagnostic * 2),
            (self.source.as_uri(), (self.folder / "other").as_uri()),
            (":321\n", ":320\n"),
            ("await detail_early_proof", "await something"),
            ("^^^^^", "^^^^"),
            ("Unexpected reserved word", "other"),
            ("utils:346:16", "utils:346:17"),
            ("Node.js v22.23.5", "Node.js v22.23.4"),
            (f"# Subtest: {self.source}", "# Subtest: other"),
            ("not ok 2", "not ok 3"),
            ("not ok 2", "ok 3"),
            ("354.954323", "NaN"),
            (":1:1'", ":2:1'"),
            ("exitCode: 1", "exitCode: 0"),
            ("signal: ~", "signal: 'SIGTERM'"),
            ("ERR_TEST_FAILURE", "OTHER"),
            ("ok 4 - delta", "ok 3 - delta"),
            ("1..4", "1..3"),
            ("# fail 1", "# fail 0"),
            ("# duration_ms 1234", ""),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, self.log)
                with self.assertRaises(ValueError):
                    self.parse(self.log.replace(old, new, 1))

    def test_rejects_wrong_inputs_and_false_module_assertions(self):
        for changes in (dict(node="v22.23.4"), dict(exitCode=0), dict(cases={}), dict(probes={})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.parse(self.log, **changes)
        self.path.write_text(self.log)
        with self.assertRaisesRegex(ValueError, "Unregistered module"):
            audit.outcomes(self.folder, self.meta, self.files, {audit.HISTORY + audit.MODULE + ":17": 1})
        self.source.write_text("// Changed input\n")
        with self.assertRaisesRegex(ValueError, "Unexpected history"):
            self.parse(self.log)

    def test_rejects_wrong_file_order(self):
        self.sites.return_value.reverse()
        with self.assertRaisesRegex(ValueError, "Misplaced module failure"):
            self.parse(self.log)

    def test_other_file_reuses_no_exception_for_nonsequential_tap(self):
        self.files[1] = "unrelated.test.mjs"
        with self.assertRaisesRegex(ValueError, "Unexpected result #3"):
            self.parse(self.log)
        self.sites.assert_not_called()
