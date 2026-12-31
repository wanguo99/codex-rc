"""INT-086. Verify the completion gate separately from the two original shutdown failures."""

import argparse
import os
from pathlib import Path
import re

from batch import ROOT, require
from candidate_controls import bound
import decision_086_drain as drain
from scripts.build.common import digest

PINS = drain.PINS
JOBS = drain.JOBS
CASES = {"drain": "INT-086"}
conforms = drain.conforms
expected = drain.window.expected


def observations(raw, group, case):
    require(group == "A" and case == "drain", "Wrong control")
    status = re.findall(rb"^INT086 shutdown .*?$", raw, re.M)
    require(status == [b"INT086 shutdown 1 0 0 0 0 0"], "Unclean shutdown")
    return drain.observations(raw.replace(status[0] + b"\n", b""), group, case)


def prepare(folder, group, pins):
    fields = drain.prepare(folder, group, pins)
    original = Path(drain.__file__)
    return fields | {original.name: digest(original)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    directory = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(
        directory.is_relative_to(ROOT / ".local") and not directory.stat().st_mode & 0o077, "Private TMPDIR"
    )
    run = bound(
        drain.window.first.service.run,
        PINS=PINS,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(run("019", a.matrix.resolve(strict=True), a.output.absolute()))
