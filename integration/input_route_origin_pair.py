"""IT486.278.R. Replay 018 D input_browser with two exact page matchers, optionally holding H067."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil

from batch import require
from candidate_controls import bound
import input_023_exact
import input_route_origin as driver
from scripts.build.common import digest
import service_018 as service

SUITES = ("input_browser",)
reviewed = bound(service.reviewed, SUITES=SUITES)


def adapt(raw, held):
    require(
        sha256(raw).hexdigest() == driver.ORIGINAL and raw.count(input_023_exact.BEFORE) == 1,
        "Wrong H101 or original input",
    )
    source = driver.script(raw, "exact")
    if not held:
        require(source.count(driver.MAIN.encode()) == 1, "Missing observation")
        source = source.replace(b"; " + driver.MAIN.encode(), b"")
    return source.replace(input_023_exact.BEFORE, input_023_exact.AFTER)


def run(args):
    args.matrix = args.matrix.resolve(strict=True)
    parent = args.output.absolute().parent.stat()
    require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o077, "Private directory required")
    args.pair, args.suite = "D", SUITES
    pins, target, proof = driver.candidate(args.matrix)

    def stage(*values):
        require(values[2:6] == (target, proof, "D", pins), "Wrong pair")
        lab = service.stage(*values)
        js = lab / "scripts" / input_023_exact.NAME
        require(
            js.resolve() == js
            and js.stat().st_nlink == 1
            and digest(lab / "scripts/test_rust_input_browser.py")
            == driver.input_023.INPUTS["test_rust_input_browser.py"]
            and digest(lab / "frontend/node_modules/playwright-core/lib/coreBundle.js") == driver.routes.CORE
            and digest(lab / "frontend/package-lock.json") == driver.routes.LOCK,
            "Different pairing inputs",
        )
        helper = lab / "scripts/input_route_origin.mjs"
        require(not helper.exists(), "Helper exists")
        if args.hold:
            shutil.copyfile(Path(driver.__file__).with_suffix(".mjs"), helper)
        js.write_bytes(adapt(js.read_bytes(), args.hold))
        return lab

    command = bound(
        service.command,
        REGISTER="import sys;sys.path.insert(0,'scripts');import rust_regression;rust_regression.main()",
    )
    execute = bound(service.execute, stage=stage, command=command)
    return bound(service.run, reviewed=reviewed, execute=execute, __file__=__file__)(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--hold", action="store_true")
    parser.set_defaults(browsers=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
