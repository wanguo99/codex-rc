"""Additional isolated assertions for specific UI consequences outside the page."""

import hashlib
import inspect
import os
from pathlib import Path
import subprocess
import sys
import unittest

from contracts import require, read
from ledger import dumps
from snapshot import BASE, BOOK, ROOT, check_area

MODULES = (
    "test_extensions.ImageTests",
    "test_extensions.WorkspaceTests",
    "test_extensions.CacheBudgetTests",
    "proof_notices.NoticeRouting",
    # Select only the new cases. Inherited mainline tests belong to the fixtures suite.
    "proof_order.OrderLimits.test_persisted_rank_keys",
    "proof_order.OrderLimits.test_persisted_legacy_order",
    "proof_order.OrderLimits.test_insufficient_safe_integer_slots",
    "proof_order.OrderLimits.test_last_safe_slot_and_reuse",
    "proof_order.OrderLimits.test_full_existing_set_can_be_reordered",
    "proof_order.OrderLimits.test_target_count_boundary",
    "proof_order.OrderLimits.test_server_assigns_ranks",
)


def fingerprint():
    h = hashlib.sha256(BASE.encode())
    for path in (Path(__file__), BOOK / "tests/proof_notices.py", BOOK / "tests/proof_order.py"):
        h.update(path.read_bytes())
    return h.hexdigest()


def perform(lab):
    target = lab / "cross.json"
    require(not target.is_symlink() and (not target.exists() or target.stat().st_nlink == 1), target)
    run = subprocess.run(
        [lab / "venv/bin/python", "-B", Path(__file__), lab],
        cwd=lab / "run",
        env={**os.environ, "PYTHONPATH": os.pathsep.join(("backend", "tests", str(BOOK / "tests")))},
        capture_output=True,
        text=True,
    )
    log = lab / "logs"
    log.mkdir(exist_ok=True)
    (log / "cross.log").write_text(run.stderr)
    if run.returncode:
        print(run.stderr[-1800:], file=sys.stderr)
        run.check_returncode()
    target.write_text(run.stdout)
    checked(lab)
    print("PASS cross")


def checked(lab):
    row = read(lab / "cross.json")
    require(
        row["base"] == BASE and row["source"] == fingerprint() and row["passed"] is True,
        "Outdated cross checks",
    )
    require(len(row["cases"]) == 21, "Missing additional checks")
    return row


def run(lab):
    require(Path.cwd() == lab / "run", "Use the isolated run tree")
    cases = []

    def visit(s):
        for case in s:
            if isinstance(case, unittest.TestSuite):
                visit(case)
            else:
                cases.append(case)

    visit(unittest.defaultTestLoader.loadTestsFromNames(MODULES))
    outputs = {}
    for item in cases:
        method = inspect.unwrap(getattr(item, item._testMethodName))
        name = Path(inspect.getfile(method))
        if name in (BOOK / "tests/proof_notices.py", BOOK / "tests/proof_order.py"):
            ref = name.relative_to(ROOT)
        else:
            ref = name.relative_to(lab / "run")
            require(ref.as_posix() == "tests/test_extensions.py", ref)
        outputs[item.id()] = f"{ref}:{inspect.getsourcelines(method)[1]}"
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(cases))
    require(
        result.wasSuccessful()
        and not result.skipped
        and not result.expectedFailures
        and result.testsRun == len(outputs) == 21,
        "Incomplete or failed test",
    )
    print(dumps(dict(base=BASE, source=fingerprint(), passed=True, cases=outputs)))


if __name__ == "__main__":
    run(check_area(sys.argv[1]))
