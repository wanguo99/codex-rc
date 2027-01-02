"""Execute Y001-Y019 from the pinned web archive with the current Python source and A/B assets."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

from batch import ROOT, FE, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from unit_index import linked
from web_lab import run_browser

TESTS = "docs/web-feature-inventory/tests"
MODULES = ("proof_notices", "proof_order", "route_checks")
COMMAND = """
import json, sys, unittest
sys.path.insert(0,"docs/web-feature-inventory/tests")
names=sys.argv[1:]
suite=unittest.TestLoader().loadTestsFromNames(names)
seen={}
class Results(unittest.TextTestResult):
    def startTest(self, test):
        key=test.id()
        if key in seen or key not in names: raise RuntimeError("Unmatched test")
        seen[key]="incomplete"
        super().startTest(test)
    def addSuccess(self,test):
        seen[test.id()]="ok"
        super().addSuccess(test)
    def addFailure(self,test,error):
        seen[test.id()]="failure"
        super().addFailure(test,error)
    def addError(self,test,error):
        seen[test.id()]="error"
        super().addError(test,error)
    def addSkip(self,test,reason):
        seen[test.id()]="skipped"
        super().addSkip(test,reason)
result=unittest.TextTestRunner(buffer=True, verbosity=2,resultclass=Results).run(suite)
print("INTEGRATION-Y "+json.dumps(seen),flush=True)
sys.exit(0 if result.wasSuccessful() else 1)
"""


def selection(web):
    selected = {key: value for key, value in web.items() if key.split(".")[0] in MODULES}
    require(
        sorted(selected.values()) == [f"Y{i:03d}" for i in range(1, 20)]
        and len(selected) == 19
        and all(re.fullmatch(r"\w+\.\w+\.test_\w+", name) for name in selected),
        "Review Y test selection",
    )
    return selected


def observations(log, code, selected):
    records = [
        json.loads(s.removeprefix("INTEGRATION-Y "))
        for s in log.splitlines()
        if s.startswith("INTEGRATION-Y ")
    ]
    require(len(records) == 1 and list(records[0]) == list(selected), "Missing, extra or reordered Y case")
    cases = records[0]
    require(set(cases.values()) <= {"ok", "failure", "error", "skipped"}, "Incomplete Y case")
    require(code == int(bool(set(cases.values()) & {"failure", "error"})), "Test status mismatch")
    return {selected[key]: value for key, value in cases.items()}


def run(args):
    os.umask(0o077)
    require(
        __debug__ and os.geteuid() != 0 and sys.prefix != sys.base_prefix,
        "Use the unprivileged test environment",
    )
    pins = read_pins(args.pins)
    matrix = args.matrix.resolve(strict=True)
    src = context(matrix, pins)
    selected = selection(linked(pins["main"])[1])
    out = args.private.absolute()
    require(
        out == out.resolve() and not out.is_relative_to(ROOT) and not out.is_relative_to(matrix),
        "Private results only",
    )
    out.mkdir(mode=0o700)
    empty = out / "unused"
    empty.mkdir()
    result = dict(batch=src[0]["batch"], python=pins["main"], scripts=pins[FE], groups={})
    for group in "AB":
        target, proof = checked_group(matrix, src, group)
        source = out / group
        source.mkdir()
        extract(ROOT, pins["main"], source, ["backend", "tests"])
        extract(ROOT, pins[FE], source, [f"{TESTS}/{name}.py" for name in MODULES])
        shutil.copytree(target / "frontend/dist", source / "frontend/dist")
        web = manifest(source / "frontend/dist")["sha256"]
        require(web == proof["frontendSha256"], "Changed frontend")
        command = [sys.executable, "-B", "-W", "error", "-c", COMMAND, *selected]
        execution = run_browser(source, empty, out, "none", group, command)
        log = out / (group + ".log")
        cases = observations(log.read_text(), execution.returncode, selected)
        result["groups"][group] = dict(
            run=proof["run"], web=web, log=digest(log), exit=execution.returncode, cases=cases
        )
        print(group, sum(v == "ok" for v in cases.values()), "of", len(cases))
    with args.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2), file=stream)
    return int(any(v != "ok" for g in result["groups"].values() for v in g["cases"].values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("pins", "matrix", "private", "output"):
        cli.add_argument(arg, type=Path)
    sys.exit(run(cli.parse_args()))
