"""Replay the Y references of a frontend stage on the repository's synthetic Python fixtures.

Use the project virtual environment and build frontend/dist first. Each case is
bound to its actual module, method and source file, without interpreting a
server test as coverage of a browser interaction.
"""

import argparse
import inspect
import io
import json
from pathlib import Path
import sys
from time import monotonic
import unittest

from matrix import HISTORY, ROOT, index, matrix, read, require, validate
from run_browser import digest


def references(rows):
    acceptance = index(read("acceptance/interaction.jsonl"))
    cases = index(row for row in read("evidence/runtime/web.jsonl") if row["record"] == "python")
    grouped = {}
    for row in rows:
        key = row["id"]
        for reference in acceptance[key].get("relatedPython", []):
            grouped.setdefault(reference, []).append(key)
    for key in sorted(grouped):
        yield key, cases[key], grouped[key]


def execute(rows):
    require(Path.cwd() == ROOT, "Run from the repository root")
    require((ROOT / "frontend/dist/index.html").is_file(), "Build frontend before testing")
    sys.path[:0] = [str(ROOT / name) for name in ("backend", "tests", HISTORY)]
    refs = {}
    suite = unittest.TestSuite()
    for key, record, interactions in references(rows):
        module, cls, method = record["case"].split(".")
        path = record["source"].split(":")[0]
        require(
            path in (f"tests/{module}.py", f"{HISTORY}{module}.py")
            and (module.startswith("test_") or module in ("route_checks", "proof_notices", "proof_order"))
            and method.startswith("test_"),
            f"Review Python collection {key}",
        )
        case = getattr(__import__(module), cls)(method)
        require(isinstance(case, unittest.TestCase) and case.id() == record["case"], key)
        function = inspect.unwrap(getattr(case, method))
        require(Path(inspect.getfile(function)).resolve() == ROOT / path, f"Review moved test {key}")
        require(case.id() not in refs, f"Duplicate case {key}")
        refs[case.id()] = {
            "id": key,
            "case": case.id(),
            "source": f"{path}:{inspect.getsourcelines(function)[1]}",
            "items": interactions,
            "passed": False,
        }
        suite.addTest(case)

    class Result(unittest.TextTestResult):
        def addSuccess(self, test):
            refs[test.id()]["passed"] = True
            super().addSuccess(test)

    started = monotonic()
    details = io.StringIO()
    result = unittest.TextTestRunner(stream=details, resultclass=Result).run(suite)
    print(
        json.dumps(
            {
                "record": "python",
                "seconds": round(monotonic() - started, 3),
                "python": sys.version.split()[0],
                "backend": digest(ROOT / "backend"),
                "assets": digest(ROOT / "frontend/dist"),
                "cases": len(refs),
                "ran": result.testsRun,
            }
        )
    )
    for item in refs.values():
        print(json.dumps(item, separators=(",", ":")))
    require(
        result.wasSuccessful()
        and result.testsRun == len(refs)
        and all(item["passed"] for item in refs.values()),
        "Review failed, skipped or incomplete Python cases",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", help="FE1 or FE1.5. Omit to select all active W numbers.")
    args = parser.parse_args()
    rows = matrix()
    validate(rows)
    if args.owner:
        rows = [r for r in rows if args.owner in (r["owner"], r["owner"].split(".")[0])]
        require(rows, "No such stage")
    execute(rows)
