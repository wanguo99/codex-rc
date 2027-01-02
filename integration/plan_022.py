"""Recheck INT-044 on 022 B using the original FE13 scope and FE8 eligibility cases."""

from pathlib import Path

from batch import require
from decision_022 import LOCK
import plan_018
import replay
import replay_trace
from scripts.build.common import digest
from supplement_018_goal import INPUTS

CASES = {name: plan_018.CASES[name] for name in ("scope-revoke", "limit-permission", "limit-proposal")}
FIXTURES = INPUTS | {
    "registry_fixture.mjs": replay_trace.REGISTRY_019,
    "goal_limits_pair.mjs": "5a60e8478f98648fcbec362ed99e3c5e87106e07f6cf0cf2e981c0516079785b",
}


def prepare(src, scenarios, group):
    require(group == "B" and scenarios == ["clients", *CASES], "Expected B with both permission boundaries")
    folder = src / "scripts/frontend_acceptance"
    require(all(digest(folder / name) == value for name, value in FIXTURES.items()), "Review Goal fixtures")
    plan_018.prepare(src, scenarios, group)


def inputs(description=__doc__):
    cli = replay.parser(description)
    cli.add_argument("--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium"])
    cli.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    cli.set_defaults(groups=["B"], cases=list(CASES))
    args = cli.parse_args()
    require(digest(args.pins) == LOCK, "Expected frozen 022 candidate")
    require(
        digest(Path(plan_018.__file__)) == "3bd0ab82206314a6a730fb4a9d8625f9edf34e7aa8dd3aac1464cc81dcb41596",
        "Review Goal requirements",
    )
    return args


if __name__ == "__main__":
    raise SystemExit(replay.run(inputs(), cases=CASES, prepare_extra=prepare, assess=plan_018.assess))
