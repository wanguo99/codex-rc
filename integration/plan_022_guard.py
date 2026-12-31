"""INT-048 control on 022 B. Keep late Plan settings receipts separate from access revocation."""

from batch import require
from candidate_controls import bound
import goal_flows
import plan_018
import plan_022
import replay
import replay_trace

CASES = {name: plan_018.CASES[name] for name in ("guard-early", "guard-synced")}


def prepare(src, scenarios, group):
    require(group == "B" and scenarios == ["clients", *CASES], "Run the two catalog timings separately")
    folder = src / "scripts/frontend_acceptance"
    require(goal_flows.fingerprint(folder) == goal_flows.REVIEWED_017, "Changed Goal guards")
    # Only the registry adds helpers. Keep the exact late-receipt, draft and native checks.
    select = bound(
        goal_flows.select_flows,
        COMMON=goal_flows.COMMON | plan_018.TASKS,
        REGISTRY_017=replay_trace.REGISTRY_019,
    )
    select(src, [name.replace("guard-", "goalretain-") for name in CASES], group)


if __name__ == "__main__":
    args = plan_022.inputs(__doc__)
    args.cases = list(CASES)
    raise SystemExit(replay.run(args, cases=CASES, prepare_extra=prepare, assess=plan_018.assess))
