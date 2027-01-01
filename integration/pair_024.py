"""Select the reviewed login wait only for a matching, published Web pair."""

from types import SimpleNamespace

from batch import ROOT, read_pins, require
from candidate_controls import bound
import paired
import replay
import replay_trace
from scripts.build.common import read


def run(args, *, prepare_extra=None, select_goals=None, cases=None, assess=None):
    public = read(ROOT / "docs/acceptance" / args.pins.stem / "matrix.json")
    require(
        read_pins(args.pins) == {k: v["commit"] for k, v in public["branches"].items()}
        and read(args.matrix / "versions.json")["batch"] == public["batch"]
        and set(args.groups) <= public["groups"].keys(),
        "Wrong Web pair",
    )
    install = bound(replay_trace.install, REGISTRY=replay_trace.REGISTRY_024)
    local = SimpleNamespace(**(vars(replay_trace) | {"install": install}))
    return bound(replay.run, replay_trace=local)(
        args, prepare_extra=prepare_extra, select_goals=select_goals, cases=cases, assess=assess
    )


if __name__ == "__main__":
    raise SystemExit(bound(paired.cli, run=run)())
