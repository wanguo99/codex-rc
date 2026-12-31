"""022 import regressions and new missing_revision, on frozen 023 D with its unchanged verifier."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from batch import BE, ROOT, git, require
from candidate_controls import bound
from evidence import context
import import_022 as previous
from scripts.build.common import digest
import service_018 as service

PINS = ROOT / "integration/batches/023.json"
PIN_SHA = "1d49eeb2ecb2b722dcbef20207900e481128938a1acd65b0217b21c9886e24f9"
BATCH = "9c1010a622fe47028f65f421caf1ce2a"
INVENTORY = "100b6b2e1348b8da89b2a4f709374295dc417a88"
SUITE = "import_recovery"
CASES = (*previous.NEW, "missing_revision", *previous.CONTROLS)
REGISTER = bound(previous.register, CASES=CASES)
FILE = previous.FILE
VERIFY = "ea8a91efe30cc803065fc91a64870428ff6369e3b2d04b627a707d934d0854a9"
MATRIX = "scripts/rust_matrix.py"
VERIFIER = "9b5b1b7c3848e96197ab879906c29b37eda44716678709b9851e69d24d07e9d1"
CONTRACT = "ce0805bf2f6ba89e6bcda0fbbe00dcecfe3f4de3e4dba2529ac0ca0f35241876"
STOCK = {case: (case, None) for case in CASES}


def reviewed(suites=(SUITE,)):
    pins, ids = bound(
        service.reviewed,
        PINS=PINS,
        PIN_SHA=PIN_SHA,
        INVENTORY=INVENTORY,
        SUITES=(SUITE,),
    )(suites)
    require(
        pins["main"] == INVENTORY
        and not git(ROOT, "diff", "--name-only", INVENTORY, pins[BE], "--", *service.CHECKED),
        "Review 023 HTTP inventory",
    )
    for name, expected in ((FILE, VERIFY), (MATRIX, VERIFIER), (service.CONTRACT, CONTRACT)):
        require(sha256(git(ROOT, "show", pins[BE] + ":" + name)).hexdigest() == expected, "Changed 023 file")
    return pins, ids


def checked(lab, script):
    require(
        digest(lab / MATRIX) == VERIFIER
        and digest(lab / service.CONTRACT) == CONTRACT
        and digest(lab / FILE) == script,
        "Changed Rust import inputs",
    )


def attempt(args, pins, case, adapt, entry):
    source = git(ROOT, "show", pins[BE] + ":" + FILE)
    script = adapt(source).encode() if adapt else source
    expected = sha256(script).hexdigest()
    require(bool(adapt) == (expected != VERIFY), "Unexpected script adaptation")

    def stage(*inputs):
        lab = service.stage(*inputs)
        checked(lab, VERIFY)
        if adapt:
            (lab / FILE).write_bytes(script)
            checked(lab, expected)
        return lab

    command = bound(service.command, REGISTER=REGISTER(case))
    execute = bound(service.execute, INVENTORY=INVENTORY, stage=stage, command=command)
    launch = bound(service.run, INVENTORY=INVENTORY, reviewed=reviewed, execute=execute)
    identity = uuid4().hex
    output = args.output
    status = launch(args)
    checked(output / "lab", expected)
    record = dict(
        batch=BATCH,
        attempt=identity,
        group="D",
        case=case,
        mode=output.name,
        diagnostic=bool(adapt),
        fixture=expected,
        verifier=VERIFIER,
        selector=sha256(REGISTER(case).encode()).hexdigest(),
        entry=digest(Path(entry)),
        runner=digest(Path(__file__)),
        manifest=digest(output / "service.json"),
        exit=status,
    )
    with (output / "023.json").open("x") as stream:
        print(json.dumps(record, sort_keys=True), file=stream)
    print(output.name, identity[:8], status, flush=True)
    return status


def run(args, variants=STOCK, entry=__file__):
    pins, _ = reviewed()
    root = args.output.absolute()
    require(
        root == root.resolve()
        and root.parent.is_relative_to(ROOT / ".local")
        and not root.is_relative_to(args.matrix.resolve())
        and root.parent.stat().st_mode & 0o077 == 0,
        "Private output required",
    )
    require(context(args.matrix.absolute(), pins)[0]["batch"] == BATCH, "Different 023 matrix")
    root.mkdir(mode=0o700)
    os.environ["TMPDIR"] = str(root)
    results = []
    for mode, (case, adapt) in variants.items():
        require(case in CASES and mode.isidentifier(), "Unknown input")
        child = SimpleNamespace(
            matrix=args.matrix,
            output=root / mode,
            browsers=args.browsers,
            pair="D",
            suite=[SUITE],
        )
        results.append(attempt(child, pins, case, adapt, entry))
    return int(any(results))


def parse(description):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(run(parse(__doc__)))
