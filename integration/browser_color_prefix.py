"""Read only the 015 D engineering run stopped by the first tab-sessions theme assertion."""

import argparse
from functools import partial
import json
from pathlib import Path
import re

from batch import INT, ROOT, require
from candidate_controls import bound
import engineering
from frontend_increment import reviewed
from scripts.build.artifacts import verify_web
from scripts.build.common import digest
from verify_matrix import checked, expect

RUN = "20261230T055446Z-d81ff7b205564b60a7e3579551d86b2e"
ENGINEERING = "7606539ab88cda8a7e27043eb1598648d8d82bd4b752f7a43be958f982cc24fe"
LOG = "3d1f4777ef5fe492066092539df5fa09ef241b1de63fb7eba89382cf165f42ee"
BROWSER = "21f2f187ae35c7873deedfeb4baea55926ad078b758a5e8ab8a4421a105ef0d8"
TAPS = {
    "operations": 110,
    "conversation": 60,
    "tasks": 68,
    "task-review": 28,
    "usage": 24,
    "delta": 16,
    "review": 34,
    "fe13": 385,
    "workspace-domains": 695,
}


def assertion(text):
    markers = (
        "> node tests/tab-sessions.mjs && node tests/theme.mjs",
        "AssertionError [ERR_ASSERTION]",
        "'light' !== 'dark'",
        "at assertTheme (file:///work/src/rust-frontend/tests/tab-sessions.mjs:280:12)",
        "at async file:///work/src/rust-frontend/tests/tab-sessions.mjs:330:3",
        "actual: 'light',",
        "expected: 'dark',",
        "operator: 'strictEqual'",
    )
    positions = [text.find(k) for k in markers]
    require(
        all(text.count(k) == 1 for k in markers) and positions == sorted(positions), "Different theme failure"
    )
    return dict(
        entry="tab-sessions.mjs",
        caller=330,
        assertion=280,
        field="color-scheme",
        expected="dark",
        actual="light",
        operator="strictEqual",
    )


def passing(text, expected):
    counts = engineering.tap(text)
    require(
        counts["tests"] == counts["pass"] == expected
        and re.findall(r"^ok (\d+) - ", text, re.M) == [str(i) for i in range(1, expected + 1)],
        "Missing or skipped tests",
    )
    return counts


def first_browser(archive, stamp, group, batch, *, root, source, content, matrix):
    require(
        group == "D"
        and batch == matrix["batch"]
        and stamp["run"] == RUN
        and stamp["commit"] == source
        and stamp["dirty"] is True
        and stamp["profile"] == matrix["groups"]["D"]["profile"],
        "Wrong first attempt",
    )
    state = expect(
        checked(archive / "test-frontend.json"),
        **stamp,
        task="test-frontend",
        status="failed",
        error="CalledProcessError",
        exitCode=1,
    )
    require(
        not (archive / "test-backend.json").exists() and not (archive / "test-backend").exists(),
        "Unexpected later tests",
    )
    folder = archive / "test-frontend"
    names = {k + ".tap" for k in TAPS} | {"browser.log", "browser.failed", "precompression.json"}
    require(
        {f.name for f in folder.iterdir()} == names
        and all(f.is_file() and not f.is_symlink() for f in folder.iterdir())
        and not (folder / "browser.failed").stat().st_size,
        "Wrong reports",
    )
    expect(
        checked(folder / "precompression.json"),
        files=verify_web(root / "output" / stamp["profile"] / "target" / "frontend")["files"],
    )
    browser = folder / "browser.log"
    require(
        digest(browser) == BROWSER
        and content.count(browser.read_text()) == 1
        and content.endswith("test-frontend: exit 1\n")
        and re.findall(r"^config-.*$", content, re.M) == [f"{stamp['profile']} {source} dirty {RUN}"],
        "Changed browser log",
    )
    results = {}
    offset = 0
    for suite, n in TAPS.items():
        tap = (folder / (suite + ".tap")).read_text()
        require(content.count(tap) == 1 and content.find(tap) >= offset, "TAP not in order")
        results[suite] = passing(tap, n)
        offset = content.index(tap) + len(tap)
    require(content.index(browser.read_text()) >= offset, "Missing archived suites")
    return dict(
        status="failed",
        exit=1,
        seconds=state["seconds"],
        tap=results,
        reports={k: digest(folder / k) for k in names},
        browser=assertion(browser.read_text()),
        logSha256=LOG,
    )


def collect(root):
    pins, matrix = reviewed("015")
    versions = checked(ROOT / "docs/acceptance/015/versions.json")
    log = root.with_name(root.name + ".log")
    require(
        log.resolve() == log and digest(log) == LOG and digest(Path(engineering.__file__)) == ENGINEERING,
        "Changed source or run",
    )
    handler = partial(first_browser, root=root, source=pins[INT], content=log.read_text(), matrix=matrix)
    record = bound(engineering.result, failed_web=handler)(
        root, pins, "D", matrix, versions, failed_frontend=True, failed_python_tests=False, incomplete=False
    )
    require(
        record["sameBinary"]
        and record["run"] == RUN != matrix["groups"]["D"]["run"]
        and record["suites"]["backend"] == {"status": "not-run"},
        "Different engineering candidate",
    )
    return dict(record, collector=digest(Path(__file__)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    data = collect(args.root.resolve(strict=True))
    with args.out.open("x") as stream:
        print(json.dumps(data, sort_keys=True, indent=2), file=stream)
    print(data["suites"]["frontend"]["browser"])
