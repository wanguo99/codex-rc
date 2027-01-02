"""INT-049. Replay the original 023 order_seen suite against the D build and Python reference."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

from batch import BE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
from scripts.build.common import digest
import service_018 as service
from waits_023 import BATCH, LOCK

CONFIG = ROOT / "integration/batches/023.json"
PUBLIC = ROOT / "docs/acceptance/023/matrix.json"
INVENTORY = "100b6b2e1348b8da89b2a4f709374295dc417a88"
SUITES = ("order_seen",)
INPUTS = {
    "test_rust_order_seen.py": "e3bd5157c782178134d62e1f9b4e7906a91336bfaf09658c1765feb22a33621f",
    "rust_order_seen.mjs": "f0f2f772d4991d238d608962fed415dd6a8fcd8fb1c01eff6ab9558b38fe5ea0",
    "rust_regression.py": service.DRIVER,
}


def reviewed(suites):
    require(suites == SUITES, "Only the unmodified order_seen suite is in scope")
    pins, ids = bound(service.reviewed, PINS=CONFIG, PIN_SHA=LOCK, INVENTORY=INVENTORY, SUITES=SUITES)(suites)
    require(pins["main"] == INVENTORY, "Unexpected main inventory")
    for name, expected in INPUTS.items():
        raw = git(ROOT, "show", pins[BE] + ":scripts/" + name)
        require(sha256(raw).hexdigest() == expected, "Changed INT-049 fixture")
    return pins, ids


def stage(*args):
    lab = service.stage(*args)
    for name, expected in INPUTS.items():
        require(digest(lab / "scripts" / name) == expected, "Fixture changed during assembly")
    return lab


def candidate(matrix):
    pins, ids = reviewed(SUITES)
    source = context(matrix, pins)
    public = json.loads(PUBLIC.read_bytes())
    target, proof = checked_group(matrix, source, "D")
    require(
        source[0]["batch"] == public["batch"] == BATCH and public["groups"]["D"] == proof,
        "Wrong D artifact",
    )
    return pins, ids, target, proof


def run(args):
    args.matrix = args.matrix.resolve(strict=True)
    candidate(args.matrix)
    args.pair, args.suite = "D", SUITES
    parent = args.output.absolute().parent.stat()
    require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o077, "Use a private directory")
    # order_seen is already registered. Do not add the optional 018 suite names.
    command = bound(
        service.command,
        REGISTER="import sys; sys.path.insert(0,'scripts'); import rust_regression; rust_regression.main()",
    )
    execute = bound(service.execute, stage=stage, command=command, INVENTORY=INVENTORY)
    return bound(service.run, reviewed=reviewed, execute=execute, INVENTORY=INVENTORY, __file__=__file__)(
        args
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
