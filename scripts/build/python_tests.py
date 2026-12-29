"""Run the whole unittest discovery in independent module processes.

Long-lived test processes accumulate cyclic FastAPI fixtures. A full collection
can outlast real transaction deadlines. Keep each module's original fixtures,
clock, timeouts and assertions, and reconcile every ID with the parent discovery.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


def identities(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from identities(test)
        else:
            yield test.id()


def discover():
    loader = unittest.TestLoader()
    suite = loader.discover("tests")
    if loader.errors:
        raise RuntimeError("\n".join(loader.errors))
    groups = {}
    for test in identities(suite):
        groups.setdefault(test.rsplit(".", 2)[0], []).append(test)
    if not groups:
        raise RuntimeError("No backend tests discovered")
    return groups


def ids_sha256(ids):
    return hashlib.sha256(json.dumps(sorted(ids)).encode()).hexdigest()


def run_module(module, report):
    sys.path.insert(0, str(Path("tests").resolve()))
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromName(module)
    if loader.errors:
        raise RuntimeError("\n".join(loader.errors))
    seen = []

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            seen.append(test.id())
            super().startTest(test)

    result = unittest.TextTestRunner(buffer=True, verbosity=2, resultclass=Result).run(suite)
    # A skipped subtest has its own ID but no separate startTest event.
    skipped = [test.id() for test, _ in result.skipped]
    report.write_text(
        json.dumps({"ids": seen, "skipped": len(skipped), "skippedIdsSha256": ids_sha256(skipped)})
    )
    return 0 if result.wasSuccessful() else 1


def execute(group):
    name, expected = group
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp) / "result.json"
        home = Path(temp) / "home"
        home.mkdir(mode=0o700)
        proc = subprocess.run(
            [sys.executable, "-B", "-W", "error", "-m", "scripts.build.python_tests", name, report],
            env=os.environ | {"HOME": str(home), "TMPDIR": temp, "TMP": temp, "TEMP": temp},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        data = (
            json.loads(report.read_bytes())
            if report.is_file()
            else {"ids": [], "skipped": 0, "skippedIdsSha256": ids_sha256([])}
        )
    actual = data["ids"]
    complete = Counter(actual) == Counter(expected)
    if not complete:
        print(f"{name}: executed tests differ from discovery", file=sys.stderr, flush=True)
    return {
        "module": name,
        "status": proc.returncode == 0 and complete,
        "exitCode": proc.returncode,
        "seconds": round(time.monotonic() - start, 3),
        "tests": len(actual),
        "skipped": data["skipped"],
        "idsSha256": ids_sha256(actual),
        "skippedIdsSha256": data["skippedIdsSha256"],
    }, proc.stdout


def run(output):
    start = time.monotonic()
    groups = discover()
    total = sum(map(len, groups.values()))
    # Each worker imports the complete API stack. Keep memory use bounded on CI runners.
    jobs = min(4, int(os.environ["BUILD_JOBS"]), len(os.sched_getaffinity(0)))
    print(f"Python discovery: {total} cases in {len(groups)} modules ({jobs} jobs)", flush=True)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        reports = []
        for report, log in pool.map(execute, groups.items()):
            sys.stdout.buffer.write(log)
            sys.stdout.buffer.flush()
            reports.append(report)
    elapsed = round(time.monotonic() - start, 3)
    count = sum(r["tests"] for r in reports)
    skipped = sum(r["skipped"] for r in reports)
    failed = [r["module"] for r in reports if not r["status"]]
    summary = dict(
        discovered=total, tests=count, skipped=skipped, failed=failed, seconds=elapsed, modules=reports
    )
    output.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Python verification: {count}/{total} cases, {skipped} skipped, {elapsed}s", flush=True)
    if failed or count != total:
        print("Failed or incomplete modules: " + ", ".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3:
        raise SystemExit(run_module(sys.argv[1], Path(sys.argv[2])))
    raise SystemExit(run(Path("/work/result/python-tests.json")))
