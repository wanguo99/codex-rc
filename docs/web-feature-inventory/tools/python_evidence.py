"""Observe actual Python function starts in the fixed, synthetic Web test collection."""

from collections import defaultdict
import inspect
import json
import os
from pathlib import Path
import sys
import unittest

from contracts import TOOLS, lines, require
from snapshot import check_area, BASE, BOOK, ROOT


def cases(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from cases(case)
        else:
            yield case


def run():
    lab = check_area(os.environ["RC_INVENTORY_LAB"])
    work = lab / "run"
    require(Path.cwd() == work, "Run only inside the isolated fixture tree")
    routes = os.environ["RC_INVENTORY_SUITE"] == "routes"
    tests = ["route_checks"] if routes else lines(TOOLS / "fixtures.txt")
    suite = unittest.defaultTestLoader.loadTestsFromNames(tests)
    require(not unittest.defaultTestLoader.errors, unittest.defaultTestLoader.errors)
    # Individual tests listed first also belong to broader suites. Execute each id once.
    unique = {}
    for case in cases(suite):
        unique.setdefault(case.id(), case)
    refs = {}
    for key, case in unique.items():
        method = inspect.unwrap(getattr(case, case._testMethodName))
        location = Path(inspect.getfile(method))
        if routes:
            require(location == BOOK / "tests/route_checks.py", location)
            path = location.relative_to(ROOT).as_posix()
        else:
            path = location.relative_to(work).as_posix()
            require(path.startswith("tests/test_"), path)
        refs[key] = f"{path}:{inspect.getsourcelines(method)[1]}"
    current = None
    called = defaultdict(set)
    root = str(work / "backend/codex_rc") + "/"
    monitoring = sys.monitoring
    tool = monitoring.PROFILER_ID

    def start(code, offset):
        name = code.co_filename
        if not name.startswith(root) or code.co_name.startswith("<"):
            return monitoring.DISABLE
        if current:
            called[current].add((name[len(root) :], code.co_firstlineno, code.co_name))

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            nonlocal current
            super().startTest(test)
            current = test.id()

        def stopTest(self, test):
            nonlocal current
            current = None
            super().stopTest(test)

    monitoring.use_tool_id(tool, "inventory")
    try:
        monitoring.register_callback(tool, monitoring.events.PY_START, start)
        monitoring.set_events(tool, monitoring.events.PY_START)
        result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(
            unittest.TestSuite(unique.values())
        )
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.PY_START, None)
        monitoring.free_tool_id(tool)
    if (
        not result.wasSuccessful()
        or result.skipped
        or result.expectedFailures
        or result.testsRun != len(unique)
    ):
        raise SystemExit(1)
    data = {key: {"test": ref, "called": sorted(called[key])} for key, ref in refs.items()}
    out = Path(os.environ["NODE_V8_COVERAGE"]) / "python.json"
    require(out.resolve().parent.parent == lab / "coverage", out)
    out.write_text(json.dumps({"base": BASE, "tests": data}, ensure_ascii=False))
    print(f"# pass {len(data)}")


if __name__ == "__main__":
    run()
