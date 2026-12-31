"""Verify two independent build receipts and the TAP inputs. No full matrix or release assertion."""

import argparse
import json
from pathlib import Path
import re
import sys

from batch import require, FE
from evidence import checked_group, context, swap_test
from reading_020 import CANDIDATES, ENGINES, HASH, NAMES, TEST, decode, pins
from scripts.build.common import digest
from verify_matrix import checked

EXPECTED_FAILURES = list(range(9, 15))
POINT = re.compile(
    r"""^  error: '(\{"value":1,"x":(?:0|[1-9][0-9]{0,3}),"y":(?:0|[1-9][0-9]{0,3})"""
    r""","clear":false,"hit":false\})'$""",
    re.M,
)


def matches(n, counts, content):
    """Require the specific 019 edge assertion in each failed subtest, and clean 020 runs."""
    if n == "020":
        return counts["pass"] == len(NAMES) and not POINT.search(content)
    if counts.get("failedTests") != EXPECTED_FAILURES:
        return False
    # decode() already bound every numbered TAP result to its exact title and exit status.
    blocks = re.split(r"^(?:not )?ok \d+ - .+$", content, flags=re.M)
    if len(POINT.findall(content)) != len(EXPECTED_FAILURES):
        return False
    for i in EXPECTED_FAILURES:
        block = blocks[i]
        errors = POINT.findall(block)
        if (
            len(errors) != 1
            or block.count("\n  error: ") != 1
            or "\n  code: 'ERR_ASSERTION'\n" not in block
            or "\n    jumpAtEdge (" not in block
        ):
            return False
        point = json.loads(errors[0])
        width, height = map(int, NAMES[i - 1].split()[-1].split("×"))
        if point["x"] >= width or point["y"] >= height:
            return False
    return True


def identity(home, n, group, proof, attempts):
    index = checked(home / "inputs.json")
    require(re.fullmatch("[a-f0-9]{32}", index["attempt"]), "Bad attempt")
    require(index["attempt"] not in attempts, "Repeated attempt")
    attempts.add(index["attempt"])
    expect = dict(
        attempt=index["attempt"],
        candidate=n,
        batch=CANDIDATES[n],
        group=group,
        run=proof["run"],
        web=proof["frontendSha256"],
        product=pins(n)[FE],
        fixture=pins("020")[FE],
        driver=digest(Path(__file__).with_name("reading_020.py")),
        script=HASH,
    )
    require(index == dict(expect, engines=list(ENGINES), tests=NAMES), "Changed probe")
    return expect


def collect(home, n, group, proof, attempts):
    expect = identity(home, n, group, proof, attempts)
    output = []
    differences = []
    for actual, engine in zip(
        map(json.loads, (home / "results.jsonl").read_bytes().splitlines()), ENGINES, strict=True
    ):
        log = home / f"{engine}.log"
        content = log.read_text()
        code = actual["exit"]
        require(type(code) is int and code in [0, 1], "Unexpected process result")
        counts = decode(content, code)
        row = dict(
            expect,
            engine=engine,
            log=digest(log),
            exit=code,
            state="failed" if code else "passed",
            stats=counts,
        )
        require(actual == row, "Changed reading record")
        # Only a bounded numeric hit test is public. Do not copy error messages.
        points = [json.loads(x) for x in POINT.findall(content)]
        output.append(dict(row, missed=points))
        if not matches(n, counts, content):
            differences.append(f"{n} {group} {engine}")
    return output, differences


def evidence(old, current):
    base = {}
    checks = {}
    seen = set()
    attempts = set()
    results = []
    differences = []
    for n, matrix, g in [
        ("019", old / "matrix", "B"),
        ("020", current / "matrix", "B"),
        ("020", current / "matrix", "D"),
    ]:
        if n not in base:
            base[n] = context(matrix, pins(n))
            require(base[n][0]["batch"] == CANDIDATES[n], "Wrong assembly")
        target, proof = checked_group(matrix, base[n], g)
        require(proof["run"] not in seen, "Repeated build")
        seen.add(proof["run"])
        checks[n + g] = proof
        if n == "019":
            before = target / "frontend"
        else:
            swap_test(before, target / "frontend")
        rows, mismatches = collect(current / f"second-{n}-{g}", n, g, proof, attempts)
        results.extend(rows)
        differences.extend(mismatches)
    require(checks["020B"]["frontendSha256"] == checks["020D"]["frontendSha256"], "B/D drift")
    info = dict(
        batch=CANDIDATES["020"],
        pins=pins("020"),
        partial=True,
        groups={g: checks["020" + g] for g in "BD"},
        previousSwapRejected=["B", "D"],
        tests=NAMES,
        source=TEST,
        probe=HASH,
    )
    failed = current / "read-019-B"
    require(
        b"bwrap: execvp" in (failed / "prepare.log").read_bytes()
        and not (failed / "results.jsonl").read_bytes(),
        "Review startup failure",
    )
    first = identity(failed, "019", "B", checks["019B"], attempts)
    info["setupFailure"] = dict(
        attempt=first["attempt"],
        source=digest(failed / "inputs.json"),
        log=digest(failed / "prepare.log"),
        state="not-run",
        testsPerEngine=len(NAMES),
    )
    return info, results, differences


def export(old, current, destination):
    profile, rows, differences = evidence(old, current)
    destination.mkdir(mode=0o700)
    (destination / "reading.jsonl").write_text(
        "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
    )
    (destination / "reading.json").write_text(
        json.dumps(profile, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )
    for f in ("versions", "freeze"):
        source = current / "matrix" / ("versions.json" if f == "versions" else ".local/matrix/freeze.json")
        (destination / source.name).write_bytes(source.read_bytes())
    for item in differences:
        print("Unexpected reading result", item, file=sys.stderr)
    return int(bool(differences))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("old", "current", "destination"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    raise SystemExit(export(args.old, args.current, args.destination))
