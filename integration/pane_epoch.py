"""Reconcile the archived 008 epoch mock with the 009 build failure and isolated per-engine tests."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from engineering import tap
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from terminal_review import (
    ENGINES,
    SCRIPT,
    SCRIPT_SHA,
    frozen,
    inputs,
    mock_names,
    mock_result,
    project,
    sandbox,
    selected_tools,
)
from verify_matrix import checked, expect

SUBJECT = "W23-005,014,059,060 retire a pane without ending a remote instance on epoch"
CASE = "68-epoch"
TEST = "tests/fe13/access-terminal.test.mjs"
LOG = "868f7a4e2ed301ff83610fccb77a8ab23dec3490be0dd262a72b1c55c223ac87"
PREVIOUS = "b1f6467241d6adfff093207f3362baffcb22f2803740fce79fad1c58be272dbf"
HEAD = b"> node --test --test-concurrency=1 tests/fe13/*.test.mjs\n"
RESPONSE = "response.json: Protocol error (Network.getResponseBody): No data found for resource with given identifier"
ROUNDS = 3


def first(raw):
    """Require the exact FE13 TAP segment. No free text or logs in a public receipt."""
    require(raw.count(HEAD) == 1, "Missing FE13 command")
    suite = raw.split(HEAD, 1)[1].split(b"\ntest-frontend/browser ", 1)[0].decode()
    stats = tap(suite, failed=True)
    names = re.findall(r"^(ok|not ok) (\d+) - (.+)$", suite, re.M)
    require(
        stats
        == {
            "tests": 365,
            "pass": 364,
            "fail": 1,
            "cancelled": 0,
            "skipped": 0,
            "todo": 0,
            "failedTests": [26],
        }
        and [int(i) for _, i, _ in names] == list(range(1, 366))
        and names[25] == ("not ok", "26", SUBJECT)
        and suite.count("# Subtest: " + SUBJECT + "\n") == 1
        and suite.count("1..365\n") == 1
        and re.search(rb"^test-frontend: exit 1$", raw, re.M),
        "Different original TAP outcome",
    )
    block = suite.split("not ok 26 - " + SUBJECT + "\n", 1)[1].split("\n# Subtest:", 1)[0]
    require(
        RESPONSE in block
        and TEST + ":68:3" in block
        and TEST + ":91:47" in block
        and "tests/workspace/fixture.mjs:1806:5" in block,
        "Different failure location",
    )
    return dict(
        logSha256=sha256(raw).hexdigest(),
        counts=stats,
        entry=26,
        engine="chromium",
        exit=1,
        error="Network.getResponseBody",
        accessLine=91,
        column=47,
        workspaceLine=1806,
    )


def earlier():
    folder = ROOT / "docs/acceptance/008"
    path = folder / "terminal-browser.json"
    require(digest(path) == PREVIOUS, "Changed earlier mock evidence")
    pins = read_pins(ROOT / "integration/batches/008.json")
    matrix = checked(folder / "increment.json")
    frozen("008", pins, matrix)
    proof = matrix["groups"]["B"]
    data = expect(
        checked(path)["mocks-02"],
        pins=pins,
        number="008",
        batch=matrix["batch"],
        scope="mock",
        scriptSha256=SCRIPT_SHA,
        serviceTested=False,
        webSha256=proof["frontendSha256"],
        evidenceSha256=digest(folder / "increment.json"),
        tools=selected_tools("mock"),
    )
    expect(data["groups"]["B"], run=proof["run"], binary=proof["binarySha256"])
    cases = data["cases"]
    require([r["engine"] for r in cases] == list(ENGINES), "Not all 008 engines")
    for r in cases:
        expect(r, condition="mock", view="desktop", exit=0, group=None, passed=True, failedLines={})
        require(
            r["counts"]["tests"] == r["counts"]["pass"] == len(r["cases"]) == 26 and r["cases"][CASE] is True,
            "Absent 008 epoch result",
        )
    return dict(
        batch=data["batch"],
        source=PREVIOUS,
        series="mocks-02",
        webSha256=data["webSha256"],
        playwright=data["playwright"],
        engines={r["engine"]: r["stdout"] for r in cases},
    )


def result(proc):
    row = dict(
        exit=proc.returncode, stdout=sha256(proc.stdout).hexdigest(), stderr=sha256(proc.stderr).hexdigest()
    )
    try:
        parsed = mock_result(proc, {SUBJECT: CASE})
        row.update(passed=parsed["cases"][CASE])
        if not row["passed"]:
            lines = parsed["failedLines"][CASE]
            row.update(
                lines=lines,
                reason="response-body" if 91 in lines and RESPONSE.encode() in proc.stdout else "test",
            )
    except (ValueError, KeyError, TypeError):
        row.update(passed=False, reason="timeout" if proc.returncode == 124 else "incomplete")
    return row


def run(matrix, log, output):
    os.umask(0o077)
    require(os.geteuid() != 0 and __debug__ and sys.prefix != sys.base_prefix, "Use the isolated venv")
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    require(
        output == output.resolve()
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and log == log.resolve()
        and digest(log) == LOG,
        "Require the retained original log and a fresh private output",
    )
    original = first(log.read_bytes())
    old = earlier()
    pins, build, source = inputs("009", matrix)
    proof = build["groups"]["B"]
    web = matrix / "output" / proof["profile"] / "target/frontend/dist"
    prior = read_pins(ROOT / "integration/batches/008.json")
    changed = (
        git(ROOT, "diff", "--name-only", prior[FE], pins[FE], "--", "rust-frontend").decode().splitlines()
    )
    require(
        changed == ["rust-frontend/tests/fe13/menu-assets.test.mjs", "rust-frontend/vite.config.ts"],
        "Review changes to the mock, fixture or lockfile",
    )
    tool = Path(__file__).resolve()
    report = dict(
        number="009",
        batch=build["batch"],
        pins=pins,
        group="B",
        run=proof["run"],
        scope="mock",
        webSha256=proof["frontendSha256"],
        evidenceSha256=source,
        scriptSha256=SCRIPT_SHA,
        tools=selected_tools("mock") | {tool.name: digest(tool)},
        serviceTested=False,
        case=CASE,
        earlier=old,
        initial=original,
        cases=[],
    )
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as temp:
        app = Path(temp) / "app"
        report["playwright"] = project(app, matrix, build, web)
        require(
            report["playwright"] == old["playwright"] and mock_names(app / SCRIPT)[SUBJECT] == CASE,
            "Wrong test input",
        )
        report["workspaceSha256"] = digest(app / "frontend/tests/workspace/fixture.mjs")
        command = [
            "node",
            "--test",
            "--test-concurrency=1",
            "--test-reporter=tap",
            "--test-name-pattern=^" + SUBJECT + "$",
            SCRIPT,
        ]
        for n in range(1, ROUNDS + 1):
            for engine in ENGINES:
                proc = sandbox(
                    output, [(app, "/app"), (browsers, "/browsers")], command, engine=engine, timeout=80
                )
                row = dict(round=n, engine=engine, **result(proc))
                with (output / f"{n}-{engine}.json").open("x") as stream:
                    print(json.dumps(row, sort_keys=True), file=stream)
                report["cases"].append(row)
                print(n, engine, row["exit"], row["passed"], row.get("reason", ""), flush=True)
        require(
            manifest(web)["sha256"] == manifest(app / "frontend/dist")["sha256"] == report["webSha256"]
            and original["logSha256"] == digest(log) == LOG
            and digest(app / SCRIPT) == SCRIPT_SHA
            and report["tools"] == selected_tools("mock") | {tool.name: digest(tool)},
            "Changed input",
        )
    with (output / "report.json").open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    return int(any(not row["passed"] for row in report["cases"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ("matrix", "log", "output"):
        cli.add_argument(field, type=Path)
    args = cli.parse_args()
    sys.exit(run(args.matrix.resolve(strict=True), args.log.absolute(), args.output.absolute()))
