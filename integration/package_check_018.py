"""Attest the clean-source gate on each 018 mixed tree without running package or publishing."""

import argparse
import json
from pathlib import Path

from batch import INT, read_pins, require
from engineering_018 import PINS, RUN
from evidence import context
from prepare_matrix import PROFILES, inputs
from scripts.build.common import digest, key
from verify_matrix import checked

MESSAGE = "Build rejected: Candidates require a clean, committed checkout"


def rejection(group, current, baseline, text):
    run = current["run"]
    require(
        RUN.fullmatch(run)
        and current == dict(baseline, run=run)
        and current["dirty"] is True
        and current["profile"] == PROFILES[group]
        and run != baseline["run"],
        "Changed package inputs",
    )
    require(
        text.splitlines()
        == [
            "======== build-check ========",
            f"{PROFILES[group]} {current['commit']} dirty {run}",
            "======== build-check-package ========",
            MESSAGE,
            "check-package: exit 1",
        ],
        "Unexpected preflight disposition",
    )


def verify(home):
    pins = read_pins(PINS)
    result = {}
    runs = set()
    for g in "BCD":
        original = home / ("engineering-" + g)
        path = home / ("check-package-" + g)
        require(path.resolve() == path and original.resolve() == original, "Separate private copies")
        # The private preflight intentionally starts without any previous .local receipts.
        versions, _, freeze = context(original, pins)
        require(
            versions == checked(path / "versions.json")
            and digest(path / "versions.json") == freeze["versions"]
            and key(inputs(path)) == freeze["snapshot"],
            "Replaced assembly",
        )
        rel = Path("output") / PROFILES[g] / "build/check"
        source = path / rel / "inputs.json"
        current = checked(source)
        log = home / (path.name + ".log")
        rejection(g, current, checked(original / rel / "inputs.json"), log.read_text())
        run = current["run"]
        archive = path / ".local/acceptance" / run / PROFILES[g]
        receipt = archive / "check-package.json"
        failure = checked(receipt)
        require(
            run not in runs
            and current["commit"] == pins[INT]
            and current == checked(archive / "inputs.json")
            and all(failure[k] == current[k] for k in ("commit", "profile", "run", "snapshot", "dirty"))
            and (failure["task"], failure["status"], failure["error"], failure["exitCode"])
            == ("check-package", "failed", "ValueError", 1)
            and not (path / rel / "candidate.json").exists(),
            "Unexpected package proof",
        )
        runs.add(run)
        result[g] = dict(
            batch=versions["batch"],
            log=digest(log),
            inputs=digest(source),
            proof=digest(receipt),
            profile=PROFILES[g],
            run=run,
            snapshot=current["snapshot"],
            sources=current["sources"],
            exit=1,
            reason=MESSAGE,
        )
    return dict(pins=pins, groups=result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    report = verify(a.folder)
    with a.output.open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
