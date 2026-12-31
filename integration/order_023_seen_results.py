"""Read the eight order_seen outcomes from the private single-suite run, excluding browser output."""

import argparse
from itertools import product
import json
from pathlib import Path

from batch import BE, FE, require
from message_states import unique
import order_023_seen as driver
from preflight_probe_report import exact
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from service_results import attempt, summarize

CASES = tuple(product(("saved", "newer", "removed", "failed"), ("Python", "Rust")))


def checked_operations(samples):
    sides = {}
    for side in ("python", "rust"):
        operations = {op for op, s, kind, status in samples if s == side and kind == "checked"}
        require(
            {"H073", "H074", "H114"} <= operations and ["H073", side, "rejected", 404] in samples,
            "Incomplete preference and ordering receipts",
        )
        sides[side] = operations
    require(sides["python"] == sides["rust"], "Review different reference and Rust operation sets")
    return len(sides["python"])


def markers(lines, code, checked=0):
    expected = []
    for outcome, label in CASES:
        expected.extend((f"{label} {outcome}", f"PASS {label} {outcome}"))
    if code == 0:
        require(
            checked > 0
            and lines
            == [
                *expected,
                f"PASS: {checked} v2 HTTP operations validated against the reference route models",
            ],
            "Wrong order_seen sequence or missing final checks",
        )
        count = len(expected)
    else:
        # A partial log may include a traceback. Never publish it or infer a later success.
        observed = [line for line in lines if line.startswith(("Python ", "Rust ", "PASS "))]
        require(observed == expected[: len(observed)], "Invalid partial order_seen run")
        count = len(observed)
    rows = []
    for i, (outcome, label) in enumerate(CASES):
        state = "passed" if 2 * i + 1 < count else "failed" if 2 * i < count else "not-run"
        rows.append(dict(case=outcome, service=label, state=state))
    return rows


def read(path):
    require(path.is_file() and not path.is_symlink(), "Missing regular evidence")
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def report(matrix, folder):
    pins, ids, target, proof = driver.candidate(matrix)
    sha = proof["binarySha256"]
    web = proof["frontendSha256"]
    build = digest(target / "backend/build-evidence.json")
    lab = folder / "lab"
    for name, expected in driver.INPUTS.items():
        require(digest(lab / "scripts" / name) == expected, "Changed fixture")
    dist = lab / "frontend/dist"
    require(manifest(dist)["sha256"] == web, "Wrong Web")
    [asset] = (dist / "assets").glob("sessionPreferences-*.js")
    require(b"markSeen" in asset.read_bytes(), "Missing read coordinator")
    plan = dict(
        batch=driver.BATCH,
        pair="D",
        run=proof["run"],
        pins=pins,
        inventory=driver.INVENTORY,
        matrixSource=[pins[BE], pins[FE], build],
        binary=sha,
        web=web,
        runner=driver.INPUTS["rust_regression.py"],
        tool=digest(Path(driver.__file__)),
        suites=driver.SUITES,
    )
    exact(read(folder / "plan.json"), plan, "Different run plan")
    log = folder / "result.log"
    captures = folder / "captures"
    runs, samples = attempt(captures, log, sha, ids, driver.SUITES, driver.INVENTORY)
    result = runs["order_seen"]
    code = int(result["exit"] != 0)
    summary = summarize(ids, driver.SUITES, [("initial", runs, samples)])
    full = dict(plan, exit=code, log=digest(log), results=summary)
    exact(read(folder / "service.json"), full, "Service archive mismatch")
    checked = 0
    if not code:
        read(captures / "order_seen.json")
        checked = checked_operations(samples["order_seen"])
    rows = markers((captures / "order_seen.log").read_text().splitlines(), code, checked)
    return dict(
        plan,
        exit=code,
        log=digest(log),
        receipt=digest(folder / "service.json"),
        suite=result,
        fixtures=driver.INPUTS,
        coordinator=digest(asset),
        cases=rows,
        observations=samples.get("order_seen", []),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--check", action="store_true")
    options = cli.parse_args()
    result = report(options.matrix.resolve(strict=True), options.folder.resolve(strict=True))
    if options.check:
        exact(read(options.output), result, "Different INT-049 archive")
    else:
        with options.output.open("x") as stream:
            print(json.dumps(result, indent=2, sort_keys=True), file=stream)
    print("exit", result["exit"], "cases", [r["state"] for r in result["cases"]])
    raise SystemExit(result["exit"])
