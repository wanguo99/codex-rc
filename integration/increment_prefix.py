"""Preserve the first failed 014 B engineering run without changing prior collectors."""

import argparse
import json
from pathlib import Path
import re

from batch import INT, ROOT, require
from engineering import tap
from evidence import checked_group, context
from frontend_increment import reviewed
from scripts.build.common import digest
from verify_matrix import checked, expect

EXPECTED = dict(
    operations=110, conversation=60, tasks=68, **{"task-review": 28}, usage=24, delta=16, review=34, fe13=382
)
FIRST = "not ok 27 - W23-005,014,059,060 retire a pane without ending a remote instance on revoked"


def verify_tap(text, suite):
    rows = tap(text, failed=suite == "fe13")
    expected = EXPECTED[suite]
    require(
        re.findall(r"^(?:not )?ok (\d+) - ", text, re.M) == list(map(str, range(1, expected + 1)))
        and rows["tests"] == expected
        and rows["pass"] == expected - int(suite == "fe13")
        and rows["fail"] == int(suite == "fe13"),
        "Wrong suite coverage",
    )
    if suite == "fe13":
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


def collect(root):
    pins, matrix = reviewed("014")
    bundle = context(root, pins)
    dest, proof = checked_group(root, bundle, "B")
    reference = matrix["groups"]["B"]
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
    require(
        {p.name for p in tests.iterdir()} == {f"{k}.tap" for k in EXPECTED} | {"fe13.failed", "audit.json"}
        and not (tests / "fe13.failed").stat().st_size,
        "Unexpected report set",
    )
    expect(checked(tests / "audit.json"), status="verified", scanner="npm")
    log_path = root.with_name(root.name + ".log")
    log = log_path.read_text()
    require(
        re.findall(r"^config-.*$", log, re.M) == [f"{stamp['profile']} {pins[INT]} dirty {stamp['run']}"]
        and log.endswith("test-frontend: exit 1\n")
        and re.findall("^not ok .*", log, re.M) == [FIRST],
        "Wrong log",
    )
    parsed = {}
    offset = 0
    for name in EXPECTED:
        text = (tests / (name + ".tap")).read_text()
        require(log.count(text) == 1 and log.index(text) >= offset, "TAP missing or out of order")
        offset = log.index(text) + len(text)
        parsed[name] = verify_tap(text, name)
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
    results["backend"] = dict(status="not-run")
    return dict(
        batch=bundle[0]["batch"],
        snapshot=stamp["snapshot"],
        group="B",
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
    args = parser.parse_args()
    record = collect(args.root.absolute())
    with args.output.open("x") as out:
        print(json.dumps(record, sort_keys=True, indent=2), file=out)
    print(record["suites"]["frontend"]["tap"]["fe13"])
