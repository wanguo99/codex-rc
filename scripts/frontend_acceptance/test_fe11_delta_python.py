"""Small offline controls for the FE11 Python assertion observer."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fe11_delta_python import calls, check_counts, check_log, monitor


class PythonObservations(unittest.TestCase):
    def test_only_normal_assertion_returns_count(self):
        class Probe(unittest.TestCase):
            def test_comparison(self, value):
                self.assertEqual(value, 1)

        method = Probe.test_comparison
        line = str(method.__code__.co_firstlineno + 1)
        expected = {line: dict(method="probe." + method.__qualname__, assertion="assertEqual")}
        seen = Counter()
        stop = monitor(method.__code__.co_filename, expected, seen)
        try:
            with self.assertRaises(AssertionError):
                Probe().test_comparison(0)
            self.assertEqual(dict(seen), {})
            Probe().test_comparison(1)
            self.assertEqual(dict(seen), {line: 1})
        finally:
            stop()
        Probe().test_comparison(1)
        self.assertEqual(dict(seen), {line: 1})

    def test_a_helper_is_not_a_check_of_the_selected_test(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "subject.py"
            source.write_text(
                "class Checks:\n    def test_plan(self):\n        self.assertEqual(1,1)\n    def read_goal(self):\n        self.assertEqual(2,2)\n"
            )
            self.assertEqual(calls(source, {3}, "probe")["3"]["method"], "probe.Checks.test_plan")
            for invalid in ({2}, {5}, {3, 5}):
                with self.assertRaises(ValueError):
                    calls(source, invalid, "probe")

    def test_missing_loop_iterations_and_wrong_identifiers_fail(self):
        check_counts("api", ["119", "128"], {"119": 2, "128": 1})
        check_counts("db", ["106", "108"], {"106": 7, "108": 7})
        check_counts("capacity", ["29", "38", "45"], {"29": 4, "38": 3, "45": 1})
        for hits in (
            {"119": 1, "128": 1},
            {"119": 2, "128": True},
            {"119": 2, "132": 1},
            {"119": 3, "128": 1},
        ):
            with self.assertRaises(ValueError):
                check_counts("api", ["119", "128"], hits)
        with self.assertRaises(ValueError):
            check_counts("db", ["106", "108"], {"106": 6, "108": 7})
        with self.assertRaises(ValueError):
            check_counts("capacity", ["29", "38", "45"], {"29": 3, "38": 3, "45": 1})

    def test_skip_incomplete_duplicate_or_different_outcome(self):
        method = "m.C.test_plan"
        line = "test_plan (m.C.test_plan) ... ok\n"
        ok = line + "Ran 1 test in 0.015s\n\nOK\n"
        check_log(ok, [method])
        for bad in (
            ok.replace("ok", "skipped"),
            ok.replace("ok", "FAIL"),
            ok.replace("test_plan", "test_goal"),
            line,
            line + ok,
            ok + "extra\n",
            ok.replace("1 test", "2 tests"),
        ):
            with self.assertRaises(ValueError):
                check_log(bad, [method])


if __name__ == "__main__":
    unittest.main()
