"""INT-086. Preserve immediate shutdown but let the synthetic SSH loop make progress."""

import argparse
import os
from pathlib import Path

from batch import ROOT, require
from candidate_controls import bound
import decision_086_recheck as replay
from scripts.build.common import digest
from timing_review import change

PINS = replay.PINS
JOBS = replay.JOBS
CASES = {"observe": "INT-086"}
expected = replay.expected
conforms = replay.conforms
LIFETIME = """
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def nonblocking_exit(manager):
        opened = manager.__enter__()
        try:
            yield opened
        except BaseException:
            import sys
            if not await asyncio.to_thread(manager.__exit__, *sys.exc_info()):
                raise
        else:
            await asyncio.to_thread(manager.__exit__, None, None, None)

    async with nonblocking_exit(service) as (initial, cert, path):"""


def observations(raw, group, case):
    require(case == "observe" and group == "A", "Wrong lifecycle check")
    marker = b"INT086 shutdown 1 0 0 0 0 0\n"
    require(raw.count(marker) == 1, "Unclean shutdown")
    return replay.drain.observations(raw.replace(marker, b""), group, case)


def prepare(folder, group, pins):
    fields = replay.prepare(folder, group, pins)
    project = folder / "scripts/test_rust_project_boundary.py"
    old = "        with service as (initial, cert, path):"
    # Change only the lifetime of the client fixture's context manager.
    from textwrap import indent

    replacement = indent(LIFETIME, "    ")
    project.write_text(change(project.read_text(), old, replacement))
    compile(project.read_text(), project.name, "exec")
    return fields | {f.name: digest(f) for f in (project, Path(replay.__file__))}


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
        replay.drain.window.first.service.run,
        PINS=PINS,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(run("019", a.matrix.resolve(strict=True), a.output.absolute()))
