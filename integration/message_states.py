"""Run two simulated Web message checks against the published A assets only."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from baseline_profiles import ENGINES as VERSIONS
from batch import ROOT, read_pins, require
from evidence import checked_group, context
from observations import JOINT, MATRICES, ORIGINAL, inputs_for
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

BATCHES = {"001": ORIGINAL, "007": JOINT}
PROBE = Path(__file__).with_suffix(".mjs")
PREFIX = b"INT message "
STEPS = {
    "E05": [
        "negotiated-delta",
        "legacy-resubscribe",
        "single-reset-recovered",
        "draft-retained",
        "assets-no-actions",
    ],
    "T07": [
        "last-confirmed",
        "missing-slots-retained",
        "retry-recovered",
        "two-inspections-only",
        "assets-no-actions",
    ],
}


def published(number):
    require(number in BATCHES, "Unsupported batch")
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    public, _ = inputs_for(ROOT / f"docs/acceptance/{number}", pins)
    require(public["batch"] == BATCHES[number], "Unexpected published batch")
    return pins, public


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Repeated field")
    return dict(pairs)


def parse(raw, engine, code):
    """Keep only a checked prefix. A timeout cannot stand in for a successful second check."""
    require(engine in ENGINES, "Unexpected browser")
    rows = []
    for line in raw.splitlines():
        if not line.startswith(PREFIX):
            continue
        row = json.loads(line[len(PREFIX) :], object_pairs_hook=unique)
        require(
            type(row) is dict and row.keys() == {"id", "engine", "version", "checks", "passed"},
            "Unexpected message receipt",
        )
        require(
            len(rows) < len(STEPS)
            and row["id"] == tuple(STEPS)[len(rows)]
            and row["engine"] == engine
            and type(row["passed"]) is bool
            and type(row["checks"]) is list,
            "Unexpected message order or type",
        )
        steps = STEPS[row["id"]]
        done = row["checks"]
        require(
            done == steps[: len(done)]
            and (not row["passed"] or done == steps)
            and (
                row["version"] == VERSIONS[engine]
                or (row["version"] is None and not done and not row["passed"])
            ),
            "Unexpected check or browser version",
        )
        rows.append(row)
    complete = len(rows) == len(STEPS)
    passed = complete and all(row["passed"] for row in rows) and code == 0
    require(code != 0 or passed, "Missing or failed check with successful exit")
    return dict(
        engine=engine,
        exit=code,
        logSha256=sha256(raw).hexdigest(),
        rows=rows,
        complete=complete,
        passed=passed,
    )


def run(args):
    os.umask(0o077)
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux virtual environment",
    )
    matrix = args.matrix.absolute()
    browsers = args.browsers.resolve(strict=True)
    output = args.output.absolute()
    require(
        output == output.resolve()
        and not output.exists()
        and all(not output.is_relative_to(root) for root in (ROOT, matrix, browsers, Path(sys.prefix))),
        "Use a fresh directory outside the repository, matrix, browsers and virtual environment",
    )
    require(len(set(args.engines)) == len(args.engines), "Repeated browser")
    pins, public = published(args.number)
    src = context(matrix, pins)
    target, proof = checked_group(matrix, src, "A")
    require(
        src[0]["batch"] == public["batch"] and proof == public["groups"]["A"],
        "Expected the published A run for this batch",
    )
    source, dist = setup_web(output, matrix, pins, target, "A")
    probe = source / "frontend/tests/message_states.mjs"
    with probe.open("xb") as handle:
        handle.write(PROBE.read_bytes())
    results = []
    report = dict(
        number=args.number,
        batch=public["batch"],
        matrixSha256=MATRICES[public["batch"]],
        group="A",
        main=pins["main"],
        run=proof["run"],
        frontendSha256=proof["frontendSha256"],
        frontendFiles=proof["frontendFiles"],
        probeSha256=digest(probe),
        runnerSha256=digest(Path(__file__)),
        mode="workspace-fixture",
        serviceStarted=False,
        results=results,
    )

    def check_inputs():
        files = manifest(dist)
        require(
            files["sha256"] == proof["frontendSha256"]
            and len(files["files"]) == proof["frontendFiles"]
            and digest(probe) == report["probeSha256"] == digest(PROBE),
            "Changed A assets or probe",
        )

    check_inputs()
    for engine in args.engines:
        label = "message-states-" + engine
        command = ["timeout", "--kill-after=10s", "120s", "node", "frontend/tests/message_states.mjs"]
        status = run_browser(source, browsers, output, engine, label, command)
        check_inputs()
        log = (output / (label + ".log")).read_bytes()
        try:
            result = parse(log, engine, status.returncode)
        except ValueError:
            result = dict(
                engine=engine,
                exit=status.returncode,
                logSha256=sha256(log).hexdigest(),
                passed=False,
                invalidReceipt=True,
            )
        results.append(result)
        print(label, status.returncode, "passed" if result["passed"] else "failed", flush=True)
    report["passed"] = all(result["passed"] for result in results)
    with (output / "results.json").open("x") as handle:
        print(json.dumps(report, indent=2), file=handle)
    return int(not report["passed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", choices=BATCHES)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, required=True)
    parser.add_argument("--engines", choices=ENGINES, nargs="+", default=ENGINES)
    sys.exit(run(parser.parse_args()))
