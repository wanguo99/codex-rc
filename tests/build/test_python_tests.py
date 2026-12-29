"""Exercise failure propagation and exact discovery reconciliation without running project tests."""

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.build import python_tests


class SuiteTests(unittest.TestCase):
    def test_discovery_groups_modules_without_filtering_or_losing_duplicate_ids(self):
        cases = [unittest.FunctionTestCase(lambda: None) for _ in range(3)]
        for test, name in zip(cases, ("one.Test.alpha", "two.Test.beta", "one.Test.alpha"), strict=True):
            test.id = lambda name=name: name
        tree = unittest.TestSuite([cases[0], unittest.TestSuite(cases[1:])])
        with patch.object(unittest.TestLoader, "discover", return_value=tree):
            self.assertEqual(
                python_tests.discover(), {"one": ["one.Test.alpha"] * 2, "two": ["two.Test.beta"]}
            )
        with patch.object(unittest.TestLoader, "discover", return_value=unittest.TestSuite()):
            with self.assertRaisesRegex(RuntimeError, "No backend tests"):
                python_tests.discover()

    def test_worker_cannot_drop_duplicate_or_replace_tests(self):
        expected = ["module.Test.a", "module.Test.b"]
        for actual, code, success in (
            (expected, 0, True),
            (expected, 1, False),
            (None, 0, False),
            (expected[:1], 0, False),
            (expected[:1] * 2, 0, False),
            (expected + ["extra"], 0, False),
        ):

            def worker(args, **kwargs):
                self.assertIn("-B", args)
                self.assertIn("error", args)
                output = Path(args[-1])
                self.assertEqual(Path(kwargs["env"]["TMPDIR"]), output.parent)
                if actual is not None:
                    output.write_text(json.dumps({"ids": actual, "skipped": 0}))
                return subprocess.CompletedProcess(args, code, b"captured")

            with (
                self.subTest(actual=actual, code=code),
                patch.object(subprocess, "run", side_effect=worker),
                patch("sys.stderr"),
            ):
                summary, log = python_tests.execute(("module", expected))
                self.assertEqual(summary["status"], success)
                self.assertEqual(log, b"captured")
                self.assertEqual(summary["exitCode"], code)

    def test_real_subprocess_keeps_module_setup_and_propagates_skip_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            tests = Path(tmp) / "tests"
            tests.mkdir()
            source = tests / "test_example.py"
            source.write_text(
                "import unittest\n"
                "def setUpModule():\n    global ran\n    ran = True\n"
                "class Check(unittest.TestCase):\n"
                "    def test_setup(self): self.assertTrue(ran)\n"
                "    @unittest.skip('fixture')\n"
                "    def test_skip(self): pass\n"
            )
            script = Path(python_tests.__file__).resolve()
            for fail in (False, True):
                if fail:
                    with source.open("a") as stream:
                        stream.write("    def test_error(self): self.fail('synthetic')\n")
                out = Path(tmp) / "report.json"
                proc = subprocess.run(
                    [sys.executable, "-IB", script, "test_example", out],
                    cwd=tmp,
                    capture_output=True,
                )
                self.assertEqual(proc.returncode, int(fail), proc.stderr)
                data = json.loads(out.read_text())
                self.assertEqual(len(data["ids"]), 3 if fail else 2)
                self.assertEqual(data["skipped"], 1)
