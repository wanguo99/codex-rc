"""Check the first 014 engineering attempts, including the failed Web stage."""

import argparse
import json
from pathlib import Path
import re

from batch import INT, ROOT, require
from engineering import tap
from evidence import checked_group, context
from frontend_increment import reviewed
from scripts.build.artifacts import verify_web
from scripts.build.common import digest
from verify_matrix import checked, expect

EXPECTED = dict(
    operations=110, conversation=60, tasks=68, **{"task-review": 28}, usage=24, delta=16, review=34, fe13=382
)
FIRST = "not ok 27 - W23-005,014,059,060 retire a pane without ending a remote instance on revoked"


def verify_tap(text, suite, group="B"):
    failed = group == "B" and suite == "fe13"
    rows = tap(text, failed=failed)
    expected = EXPECTED[suite]
    require(
        re.findall(r"^(?:not )?ok (\d+) - ", text, re.M) == list(map(str, range(1, expected + 1)))
        and rows["tests"] == expected
        and rows["pass"] == expected - int(failed)
        and rows["fail"] == int(failed),
        "Wrong suite coverage",
    )
    if failed:
        failure = text.split(FIRST + "\n")
        require(
            len(failure) == 2 and rows["failedTests"] == [27] and "\nok 28 - " in failure[1],
            "Different first failure",
        )
        note = failure[1].split("\nok 28 - ", 1)[0]
        require(
            all(
                note.count(t) == 1
                for t in (
                    "expected: false",
                    "actual: true",
                    "access-terminal.test.mjs:93:18)",
                    "ERR_ASSERTION",
                )
            ),
            "Different failed assertion",
        )
    return rows


def receipt_error(suffix):
    name = "test_peer_finishes_turn_after_preflight_before_dispatch"
    order = (
        "Ran 1 test in ",
        "\nOK\n",
        "chromium PASS HTTPS simultaneous login, reload and logout",
        "chromium PASS HTTPS WSS SSH PTY echo, reopen and server logout",
        "AssertionError [ERR_ASSERTION]",
        "assert.ok(preflight)",
        "at sendRace (",
        "browser-receipts.mjs:305:12)",
        "actual: null,",
        "expected: true,",
        "ERROR: " + name,
        'probe-browser-receipts.py", line 255, in ' + name,
        "event = json.loads(await child.stdout.readline())",
        "json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)",
        "Ran 6 tests in ",
        "FAILED (errors=1)",
    )
    positions = [suffix.find(key) for key in order]
    require(
        all(suffix.count(key) == 1 for key in order)
        and sorted(positions) == positions
        and re.findall("^(?:ERROR|FAIL): ", suffix, re.M) == ["ERROR: "],
        "Different browser receipt failure",
    )
    return dict(tests=6, errors=1, test=name, sendRacePreflight=None, pythonFailure="JSONDecodeError")


def collect(root, group="B"):
    require(group in ("B", "D"), "Unreviewed group")
    pins, matrix = reviewed("014")
    bundle = context(root, pins)
    dest, proof = checked_group(root, bundle, group)
    reference = matrix["groups"][group]
    previous = checked(ROOT / "docs/acceptance/014/versions.json")
    require(
        bundle[0]["batch"] != matrix["batch"]
        and bundle[1] == matrix["sources"]
        and (bundle[0] | {k: previous[k] for k in ("batch", "preparedAt")}) == previous
        and proof["run"] != reference["run"]
        and all(
            proof[k] == reference[k] for k in ("binarySha256", "profile", "frontendFiles", "frontendSha256")
        ),
        "Changed build",
    )
    folder = root / ".local/acceptance" / proof["run"] / proof["profile"]
    require(
        list(folder.parent.parent.iterdir()) == [folder.parent] and list(folder.parent.iterdir()) == [folder],
        "Wrong number of runs",
    )
    stamp = dict(
        commit=pins[INT],
        dirty=True,
        run=proof["run"],
        profile=proof["profile"],
        snapshot=bundle[2]["snapshot"],
    )
    expect(checked(folder / "inputs.json"), **stamp)
    results = {}
    for name in ("framework", "contract", "integration"):
        out = dest / "reports" / name
        done = expect(checked(out / "report.json"), **stamp, status="verified", suite=name)
        receipt = expect(
            checked(folder / f"test-{name}.json"),
            task=f"test-{name}",
            **{k: v for k, v in done.items() if k != "suite"},
        )
        if name != "framework":
            expect(done, frontendSha256=proof["frontendSha256"])
        files = {}
        for p in (folder / ("test-" + name)).glob("*"):
            require(
                p.name in ("contracts.json", "integration.json") and digest(p) == digest(out / p.name),
                "Unexpected prefix",
            )
            files[p.name] = digest(p)
        require(
            set(files)
            == {"framework": set(), "contract": {"contracts.json"}, "integration": {"integration.json"}}[
                name
            ],
            "Missing prefix",
        )
        results[name] = dict(status="verified", seconds=receipt["seconds"], reports=files)
    status = expect(
        checked(folder / "test-frontend.json"),
        **stamp,
        task="test-frontend",
        status="failed",
        exitCode=1,
        error="CalledProcessError",
    )
    require(
        not (folder / "test-backend.json").exists() and not (folder / "test-backend").exists(),
        "Unexpected backend",
    )
    tests = folder / "test-frontend"
    extras = {"B": {"fe13.failed", "audit.json"}, "D": {"precompression.json"}}
    require(
        {p.name for p in tests.iterdir()} == {f"{k}.tap" for k in EXPECTED} | extras[group],
        "Unexpected report set",
    )
    if group == "B":
        require(not (tests / "fe13.failed").stat().st_size, "Wrong failure marker")
        expect(checked(tests / "audit.json"), status="verified", scanner="npm")
    else:
        expect(checked(tests / "precompression.json"), files=verify_web(dest / "frontend")["files"])
    log_path = root.with_name(root.name + ".log")
    log = log_path.read_text()
    require(
        re.findall(r"^config-.*$", log, re.M) == [f"{stamp['profile']} {pins[INT]} dirty {stamp['run']}"]
        and log.endswith("test-frontend: exit 1\n")
        and re.findall("^not ok .*", log, re.M) == ([FIRST] if group == "B" else []),
        "Wrong log",
    )
    parsed = {}
    offset = 0
    for name in EXPECTED:
        text = (tests / (name + ".tap")).read_text()
        require(log.count(text) == 1 and log.index(text) >= offset, "TAP missing or out of order")
        offset = log.index(text) + len(text)
        parsed[name] = verify_tap(text, name, group)
    results["frontend"] = dict(
        status="failed",
        seconds=status["seconds"],
        exit=1,
        tap=parsed,
        reports={p.name: digest(p) for p in tests.iterdir()},
        notRun=[
            "pair_legacy",
            "test-shared-login",
            "probe-browser-receipts",
            "pair_probe",
            "workspace-domains",
            "browser",
        ],
    )
    if group == "D":
        results["frontend"]["receiptProbe"] = receipt_error(log[offset:])
        results["frontend"]["notRun"] = ["pair_probe", "workspace-domains", "browser"]
    results["backend"] = dict(status="not-run")
    return dict(
        batch=bundle[0]["batch"],
        snapshot=stamp["snapshot"],
        group=group,
        matrix=matrix["batch"],
        **proof,
        sameBinary=True,
        suites=results,
        log=digest(log_path),
        collector=digest(Path(__file__)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--group", choices=("B", "D"), default="B")
    args = parser.parse_args()
    record = collect(args.root.absolute(), args.group)
    with args.output.open("x") as out:
        print(json.dumps(record, sort_keys=True, indent=2), file=out)
    print(record["suites"]["frontend"]["tap"]["fe13"])
