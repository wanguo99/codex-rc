"""Exercise failure propagation and exact discovery reconciliation without running project tests."""

from contextlib import chdir
import hashlib
import json
import os
from pathlib import Path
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
                    data = dict(ids=actual, skipped=0, skippedIdsSha256=hashlib.sha256(b"[]").hexdigest())
                    output.write_text(json.dumps(data))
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
                expected = hashlib.sha256(b'["test_example.Check.test_skip"]').hexdigest()
                self.assertEqual(data["skippedIdsSha256"], expected)

    def test_real_worker_hashes_all_skipped_subtests_without_order_dependence(self):
        root = Path(python_tests.__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, PYTHONPATH=str(root)):
            Path("tests").mkdir()
            case = "test_skips.Check.test_parts"
            for values in ((2, 1, 1), (1, 2, 1), (1, 2, 2)):
                Path("tests/test_skips.py").write_text(
                    "import unittest\n"
                    "class Check(unittest.TestCase):\n"
                    "    def test_parts(self):\n"
                    f"        for value in {values}:\n"
                    "            with self.subTest(value=value): self.skipTest('fixture')\n"
                )
                summary, log = python_tests.execute(("test_skips", [case]))
                self.assertTrue(summary["status"], log)
                self.assertEqual((summary["tests"], summary["skipped"]), (1, 3))
                ids = [f"{case} (value={value})" for value in sorted(values)]
                self.assertEqual(
                    summary["skippedIdsSha256"], hashlib.sha256(json.dumps(ids).encode()).hexdigest()
                )
