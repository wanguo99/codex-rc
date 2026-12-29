"""Exercise Python service methods and local ASGI routes with the pinned synthetic fixtures."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import sys

from batch import ROOT, read_pins, require
from evidence import context
from prepare_matrix import extract
from scripts.build.common import digest
from web_lab import run_browser

CASES = {
    "Startup": "F01_002_default F01_010_nonroot F01_011_private F01_052_options",
    "DirectReads": (
        "F02_003_policy F09_054_retry F16_019_tail F19_007_projection F19_007_empty_name "
        "F19_007_limits F19_014_limits F19_014_projection"
    ),
    "Central": "F04_003_workspace F21_092_mute_difference F23_022_inflight",
    "Capacity": "F11_029_uploads F14_002_event_slots",
}


def parse(log, code):
    wanted = {
        f"__main__.{group}.test_{name}": name[:7].replace("_", "-")
        for group, names in CASES.items()
        for name in names.split()
    }
    lines = [line for line in log.splitlines() if line.startswith("DIRECT ")]
    require(len(lines) == 1 and lines[0] == log.splitlines()[-1], "Missing summary")
    data = json.loads(lines[0][7:])
    require(lines[0][7:] == json.dumps(data, sort_keys=True), "Irregular summary")
    require(data.keys() == wanted.keys() and set(data.values()) <= {"ok", "failure", "error"}, "Wrong cases")
    require(len(re.findall(rf"^Ran {len(wanted)} tests in [0-9.]+s$", log, re.M)) == 1, "Missing test log")
    counts = Counter(data.values())
    require(code == int(counts["ok"] != len(wanted)), "Exit mismatch")
    return {k.removeprefix("__main__."): dict(feature=wanted[k], status=v) for k, v in data.items()}, counts


def run(args):
    require(__debug__ and os.geteuid() != 0 and sys.prefix != sys.base_prefix, "Use locked environment")
    os.umask(0o077)
    pins = read_pins(args.pins)
    matrix = args.matrix.resolve(strict=True)
    src = context(matrix, pins)
    folder = args.private.absolute()
    require(
        folder == folder.resolve() and not folder.is_relative_to(ROOT) and not folder.is_relative_to(matrix),
        "Use an independent private root",
    )
    folder.mkdir()
    source = folder / "main"
    source.mkdir()
    extract(ROOT, pins["main"], source, ["backend", "tests"])
    probe = source / "reference_direct.py"
    shutil.copyfile(Path(__file__).with_name(probe.name), probe)
    unused = folder / "unused"
    unused.mkdir()
    process = run_browser(
        source, unused, folder, "none", "direct", [sys.executable, "-B", "-W", "error", probe.name]
    )
    log = folder / "direct.log"
    cases, counts = parse(log.read_text(), process.returncode)
    report = dict(
        batch=src[0]["batch"],
        python=pins["main"],
        cases=cases,
        counts=counts,
        exit=process.returncode,
        probe=digest(probe),
        log=digest(log),
    )
    with args.output.open("x") as dest:
        print(json.dumps(report, sort_keys=True, indent=2), file=dest)
    print(dict(counts), [key for key, v in cases.items() if v["status"] != "ok"])
    return process.returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("pins", "matrix", "private", "output"):
        parser.add_argument(arg, type=Path)
    sys.exit(run(parser.parse_args()))
