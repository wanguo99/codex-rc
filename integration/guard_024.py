"""Replay the two P0 Goal reentry barriers with the reviewed login helper."""

from types import SimpleNamespace

from batch import require
from candidate_controls import bound
import goal_flows as flows
import plan_018
import pair_024
import replay
import replay_trace
from scripts.build.common import digest


def prepare(src, scenarios, group):
    folder = src / "scripts/frontend_acceptance"
    require(
        digest(folder / "registry_fixture.mjs") == replay_trace.REGISTRY_024
        and digest(folder / "held_response.mjs") == replay_trace.HELD_024,
        "Unexpected login helper",
    )
    require(flows.fingerprint(folder) == flows.REVIEWED_017, "Changed Goal inputs")
    selector = bound(flows.select_flows, REGISTRY_017=replay_trace.REGISTRY_024)
    helpers = SimpleNamespace(**(vars(flows) | {"select_flows": selector}))
    bound(plan_018.prepare, flows=helpers)(src, scenarios, group)


def main():
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", choices=["AB", "CD"], required=True)
    parser.add_argument("--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium"])
    args = parser.parse_args()
    args.groups = list(args.groups)
    args.cases = ["guard-early", "guard-synced"]
    args.views = ["desktop", "touch"]
    return pair_024.run(args, cases=plan_018.CASES, prepare_extra=prepare, assess=plan_018.assess)


if __name__ == "__main__":
    raise SystemExit(main())
