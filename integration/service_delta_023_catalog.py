"""Keep the same-input H065/H097 boundary experiment separate from all four unmodified suites."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from uuid import uuid4

import batch_integrity
from batch import ROOT, require
from candidate_controls import bound
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import service_delta_023 as driver

PROBE = "service_delta_023_catalog_probe.py"
SANDBOX = "71c020411370863b75ced368e4ecfeb85e0154da0d9c28b4190fccc852b7611f"


def inputs(pins, proof, lab, nonce):
    driver.verify_lab(lab, pins)
    probe = Path(__file__).with_name(PROBE)
    require(
        digest(probe) == digest(lab / PROBE) and digest(Path(batch_integrity.__file__)) == SANDBOX,
        "Changed probe or sandbox",
    )
    require(manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed Web")
    return dict(
        attempt=nonce,
        batch=driver.original.BATCH,
        run=proof["run"],
        binary=proof["binarySha256"],
        web=proof["frontendSha256"],
        pins=pins,
        tests=driver.TESTS,
        fixtures=driver.UPDATED,
        driver=digest(Path(__file__)),
        probe=digest(probe),
        sandbox=SANDBOX,
    )


def run(matrix, original, folder):
    os.umask(0o077)
    require(
        sys.platform == "linux" and os.geteuid() and sys.prefix != sys.base_prefix and __debug__,
        "Use lab venv",
    )
    require(
        folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not any(folder.is_relative_to(p) for p in (matrix, original, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Fresh private output",
    )
    pins, _, target, proof = driver.candidate(matrix)
    source = original / "lab"
    driver.verify_lab(source, pins)
    folder.mkdir(mode=0o700)
    lab = folder / "lab"
    for name in ("backend", "tests", "scripts", "frontend/dist"):
        shutil.copytree(source / name, lab / name)
    shutil.copyfile(Path(__file__).with_name(PROBE), lab / PROBE)
    plan = inputs(pins, proof, lab, uuid4().hex)
    with (folder / "plan.json").open("x") as out:
        print(json.dumps(plan, sort_keys=True), file=out)
    sandbox = bound(batch_integrity.sandbox, PROBE=PROBE, parse=lambda name, code, output: code)
    code = sandbox(lab, folder, "D", target / "backend/codex-rc")
    with (folder / "result.json").open("x") as out:
        print(
            json.dumps(
                dict(plan, exit=code, log=digest(folder / "D.out"), stderr=digest(folder / "D.err")),
                sort_keys=True,
            ),
            file=out,
        )
    return code


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "original", "folder"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    raise SystemExit(
        run(args.matrix.resolve(strict=True), args.original.resolve(strict=True), args.folder.absolute())
    )
