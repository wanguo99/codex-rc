"""Verify two independent build receipts and the TAP inputs. No full matrix or release assertion."""

import argparse
import json
from pathlib import Path
import re

from batch import require, FE
from evidence import checked_group, context, swap_test
from reading_020 import CANDIDATES, ENGINES, HASH, NAMES, TEST, decode, pins
from scripts.build.common import digest
from verify_matrix import checked


def collect(home, n, group, proof):
    index = checked(home / "inputs.json")
    require(re.fullmatch("[a-f0-9]{32}", index["attempt"]), "Bad attempt")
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
    output = []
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
        points = [
            json.loads(x)
            for x in re.findall(
                r"""^  error: '(\{"value":1,"x":\d+,"y":\d+,"clear":false,"hit":false\})'$""", content, re.M
            )
        ]
        require(not points or len(points) <= counts["fail"], "Bad hit count")
        output.append(dict(row, missed=points))
    return output


def evidence(old, current):
    base = {}
    checks = {}
    seen = set()
    results = []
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
        results.extend(collect(current / f"second-{n}-{g}", n, g, proof))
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
    first = checked(failed / "inputs.json")
    require(
        first["tests"] == NAMES
        and first["engines"] == list(ENGINES)
        and first["run"] == checks["019B"]["run"],
        "Unexpected first run",
    )
    info["setupFailure"] = dict(
        attempt=first["attempt"],
        source=digest(failed / "inputs.json"),
        log=digest(failed / "prepare.log"),
        state="not-run",
        testsPerEngine=len(NAMES),
    )
    return info, results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("old", "current", "destination"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    profile, rows = evidence(args.old, args.current)
    args.destination.mkdir(mode=0o700)
    (args.destination / "reading.jsonl").write_text(
        "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
    )
    (args.destination / "reading.json").write_text(
        json.dumps(profile, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )
    for f in ("versions", "freeze"):
        source = (
            args.current / "matrix" / ("versions.json" if f == "versions" else ".local/matrix/freeze.json")
        )
        (args.destination / source.name).write_bytes(source.read_bytes())
