"""INT-011. Interleave both listener modes with original tests 96 and 98 on either side."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
from scripts.build.common import digest
import supplement_018_picker_control as control
import supplement_018_picker_trace as trace

CASES = {name: trace.TRIO for name in ("dynamic", "fixed")}
REPEATS = 4


def build(src):
    require(
        digest(Path(control.__file__)) == "8b4f1d370a089fa68559cdb39e7c1a5133a766ff0cc32a44a8413196be49c748",
        "Changed controls",
    )
    files = bound(control.build, MODES=tuple(CASES))(src)
    entry = (src / "tests/workspace-domains.mjs").read_text()
    for mode in CASES:
        path = f"tests/int-{mode}.mjs"
        with (src / path).open("x") as stream:
            stream.write(
                replace_once(entry, "./workspace/interaction-delivery.mjs", f"./workspace/int-{mode}.mjs")
            )
        files[path] = digest(src / path)
    return files


def command(mode):
    return [*trace.command("observed")[:-1], f"frontend/tests/int-{mode}.mjs"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    execute = bound(
        trace.execute, build=build, command=command, tap=bound(trace.tap, SUITES=CASES), __file__=__file__
    )
    run = bound(trace.run, execute=execute)
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute(), tuple(CASES), REPEATS))
