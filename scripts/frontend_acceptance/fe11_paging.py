"""Run or verify independent W08 observations, preserving the main browser ledger separately."""

import argparse
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import shutil
import subprocess

from fe11_browser import green_tap, parsed, verify_commit
from fe11_snapshot import CURRENT, LIVE, inventory_digest
from matrix import BOOK, ROOT, require
from run_browser import digest

FILE = Path(__file__).with_suffix(".mjs")
SCRIPT = "scripts/frontend_acceptance/" + FILE.name
SCRIPT_SHA = "d75e27629e724710e212cb9b0203d2e884be93e57828bbadf995081e8593d0f0"
TITLES = [
    "W08 independent continuation expires, rejects late data and retries the original cursor",
    "W08 workspace poll rebuilds an interrupted page and clears its notice before retry",
]
# Direct observations only. Preserve source order, including the two independent tests.
CHECKS = {
    "W08-026": [297, 298, 299, 301, 320],
    "W08-058": [133, 134, 141, 142, 146, 147, 148, 254, 258, 259, 268, 281, 282, 284, 285, 288, 300, 304],
    "W08-062": [133, 138, 146, 155, 263, 264, 273, 274, 286, 287, 294, 295, 302, 303],
    "W08-063": [154, 155, 156, 160],
    "W08-067": [258, 267, 268, 269, 275, 279, 300, 321],
    "W08-120": [148, 154, 155, 156, 160, 317, 318, 319, 320],
    "W08-121": [
        134,
        141,
        142,
        146,
        147,
        148,
        281,
        282,
        284,
        285,
        286,
        287,
        288,
        294,
        295,
        297,
        298,
        299,
        301,
        302,
        303,
        304,
        319,
        320,
    ],
}


def checksum(file):
    return sha256(file.read_bytes()).hexdigest()


def verify_log(text, calls):
    require(
        green_tap(text) == 2 and re.findall(r"^# Subtest: (.*)$", text, re.M) == TITLES,
        "Unexpected paging tests",
    )
    expected = sorted({n for lines in CHECKS.values() for n in lines})
    require(
        len(expected) == 46 and set(calls) == set(map(str, expected)) and all(calls.values()),
        "Review paging assertions",
    )
    reports = [json.loads(line) for line in re.findall(r"^# paging (.*)$", text, re.M)]
    require(len(reports) == 2, "Missing paging markers")
    for report, lines, keys in zip(
        reports, (expected[:12], expected[12:]), ({"single"}, {"single", "elapsed", "notice"}), strict=True
    ):
        require(
            report["lines"] == lines and all(type(n) is int for n in report["lines"]),
            "Unexecuted or repeated assertion",
        )
        times = report["timing"]
        require(
            set(times) == keys
            and all(type(t) in (int, float) and isfinite(t) and t > 0 for t in times.values()),
            "Invalid timing evidence",
        )
    return [r["timing"] for r in reports]


def verify_header(path, source):
    with path.open() as stream:
        header = json.loads(next(stream))
        require(
            header.get("record") == "snapshot"
            and all(
                header[k] == source[k]
                for k in ("commit", "inventory", "engine", "source", "assets", "snapshot")
            ),
            "Different browser snapshot",
        )
        found = [row for row in map(json.loads, stream) if row.get("id") in CHECKS]
    require(
        len(found) == len(CHECKS) and {r["id"] for r in found if "successors" not in r} == CHECKS.keys(),
        "Incomplete W08 ledger",
    )


def run(frontend, lab, source):
    lab.mkdir(mode=0o700, parents=True)
    work = lab / "run"
    shutil.copytree(frontend, work / "frontend", symlinks=True, ignore=shutil.ignore_patterns(".vite"))
    script = work / SCRIPT
    script.parent.mkdir(parents=True)
    shutil.copyfile(FILE, script)
    require(
        digest(work / "frontend") == source["snapshot"] and checksum(script) == SCRIPT_SHA,
        "Invalid paging copy",
    )
    log = lab / "output.log"
    with log.open("w") as output:
        process = subprocess.run(
            ["node", "--test", "--test-concurrency=1", "--test-reporter=tap", SCRIPT],
            cwd=work,
            stdout=output,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PLAYWRIGHT_BROWSER": source["engine"], "NODE_OPTIONS": ""},
        )
    result = {**source, "exitCode": process.returncode, "log": checksum(log)}
    (lab / "paging.json").write_text(json.dumps(result, indent=2) + "\n")


def verify(lab, frontend, source):
    log = lab / "output.log"
    receipt = lab / "paging.json"
    recorded = json.loads(receipt.read_bytes())
    require(
        recorded == {**source, "exitCode": 0, "log": checksum(log)} and type(recorded["exitCode"]) is int,
        "Failed run or different paging input",
    )
    work = lab / "run"
    require(
        digest(work / "frontend") == source["snapshot"] and checksum(work / SCRIPT) == SCRIPT_SHA,
        "Changed paging copy",
    )
    calls = parsed(frontend, {SCRIPT: FILE.read_text()})[SCRIPT]
    timing = verify_log(log.read_text(), calls)
    run_id = checksum(receipt)
    yield dict(record="paging", **recorded, sha256=run_id, script=SCRIPT, timing=timing)
    for key, lines in CHECKS.items():
        yield dict(
            id=key,
            commit=source["commit"],
            engine=source["engine"],
            run=run_id[:16],
            checks=[f"{SCRIPT}:{n}" for n in lines],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend")
    parser.add_argument("--commit", required=True)
    parser.add_argument("--engine", choices=["chromium", "firefox", "webkit"], required=True)
    parser.add_argument("--browser", type=Path, help="Require a matching fe11_browser.py export")
    parser.add_argument("--verify", action="store_true", help="Verify an existing lab without running tests")
    parser.add_argument("lab", type=Path)
    args = parser.parse_args()
    frontend = args.frontend.resolve()
    lab = args.lab.resolve()
    require(
        not lab.is_relative_to(frontend) and (frontend / "dist/index.html").is_file(),
        "Expected independent lab and built frontend",
    )
    require(
        checksum(FILE) == SCRIPT_SHA and inventory_digest(BOOK) == LIVE,
        "Review paging source or product definitions",
    )
    verify_commit(frontend, args.commit)
    source = dict(
        commit=args.commit,
        inventory=CURRENT,
        engine=args.engine,
        source=digest(frontend / "src"),
        assets=digest(frontend / "dist"),
        snapshot=digest(frontend),
        scriptSha=SCRIPT_SHA,
        checkerSha=checksum(Path(__file__)),
        node=subprocess.check_output(["node", "--version"], text=True).strip(),
    )
    if args.browser:
        verify_header(args.browser, source)
    if not args.verify:
        require(
            not any(
                os.environ.get(k) for k in ("PLAYWRIGHT_BROWSER_EXECUTABLE", "PLAYWRIGHT_CHROMIUM_EXECUTABLE")
            ),
            "Use bundled browsers",
        )
        run(frontend, lab, source)
    for record in verify(lab, frontend, source):
        print(json.dumps(record, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
