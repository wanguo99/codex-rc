"""INT-016 on fixed 022. Keep the real B upgrade, the D legacy browser and new D proof cases separate."""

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
import import_021 as browser
from scripts.build.common import digest
import service_018 as service
import service_018_import as legacy
import target_019_service as original
from timing_review import change

BATCH = "2b450a0e0c374e45ac153ccc2fc7f278"
PINS = ROOT / "integration/batches/022.json"
PIN_SHA = "4935aaef69753f56d83ac39f60a677416507d4cb456d2463abcd7afee4640117"
VERIFY = "c8f6ea8521fe53b8cc838aab01df6dd9286c30d8d98a310a1222652008db27f7"
FILE = "scripts/test_rust_import_recovery.py"
NEW = (
    "stale_operation",
    "missing_operation",
    "pending_check",
    "changed_account",
    "cleared_check",
    "temporary_check",
)
CONTROLS = ("legacy_stop", "revoked", "disabled")
CASES = NEW + CONTROLS
DRIVER = bound(legacy.driver, FIXTURE=VERIFY)


def register(case):
    require(case in CASES, "Review import case")
    return change(
        service.REGISTER,
        "driver.main()",
        f'driver.OPTIONS["import_recovery"]=["--case",{case!r}]\ndriver.main()',
    )


def reviewed(suites):
    pins, ids = bound(original.reviewed, PINS=PINS, PIN_SHA=PIN_SHA)(suites)
    raw = git(ROOT, "show", pins[BE] + ":" + FILE)
    require(sha256(raw).hexdigest() == VERIFY, "Review import verifier")
    require(
        git(ROOT, "show", pins[BE] + ":" + service.CONTRACT)
        == git(ROOT, "show", pins["main"] + ":" + service.CONTRACT),
        "Review changed H079",
    )
    return pins, ids


def checks(args):
    def stage(*a):
        folder = original.stage(*a)
        require(digest(folder / FILE) == VERIFY, "Changed checkpoint cases")
        return folder

    args.suite = ["import_recovery"]
    command = bound(service.command, REGISTER=register(args.case))
    execute = bound(service.execute, stage=stage, command=command)
    return bound(service.run, reviewed=reviewed, execute=execute)(args)


def run(args):
    pins, _ = reviewed(original.IDENTITY)
    require(context(args.matrix.absolute(), pins)[0]["batch"] == BATCH, "Wrong 022 freeze")
    require(
        args.pair in ("B", "D") and (not args.checks or args.pair == "D"), "B/D only. Checkpoints require D"
    )
    args.mode = "upgrade" if args.pair == "B" else "import"
    invoke = checks
    if not args.checks:
        # Only legacy() receives the browser. revalidate() has a second, independent H075.
        migration = SimpleNamespace(run=bound(legacy.run, driver=DRIVER, FIXTURE=VERIFY))
        hooks = dict(reviewed=reviewed, import_browser=browser.first_read)
        invoke = bound(
            original.invoke,
            **hooks,
            python_upgrade=bound(original.python_upgrade, **hooks),
            migration=migration,
        )
    output = args.output.absolute()
    require(
        output.parent == output.parent.resolve(strict=True)
        and output.parent.is_relative_to(ROOT / ".local")
        and (output.parent.stat().st_mode & 0o077) == 0,
        "Choose a private directory in .local",
    )
    os.environ["TMPDIR"] = str(output.parent)
    if args.checks:
        # A failing backend script stops the remaining --case inputs and emits no
        # capture. Each independent invocation gets a fresh scratch and receipt.
        require(
            args.output.resolve() == output and not output.is_relative_to(args.matrix.resolve()),
            "New private root required",
        )
        output.mkdir(mode=0o700)
        results = []
        for case in CASES:
            child = SimpleNamespace(**vars(args))
            child.output = output / case
            child.case = case
            results.append(attempt(child, invoke))
        return int(any(results))
    return attempt(args, invoke)


def attempt(args, invoke):
    output = args.output.absolute()
    identity = uuid4().hex
    status = bound(original.run, reviewed=reviewed, invoke=invoke)(args)
    record = dict(
        attempt=identity,
        batch=BATCH,
        group=args.pair,
        scenarios=[args.case if args.checks else args.mode],
        inventory=original.CURRENT,
        fixture=VERIFY,
        selector=sha256(register(args.case).encode()).hexdigest()
        if args.checks
        else sha256(browser.first_read().encode()).hexdigest(),
        manifest=digest(output / "019.json"),
        entry=digest(Path(__file__)),
        exit=status,
    )
    with (output / "022.json").open("x") as stream:
        print(json.dumps(record, sort_keys=True), file=stream)
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", choices=("B", "D"), required=True)
    parser.add_argument("--checks", action="store_true")
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
