"""Require complete native mode and goal outcomes on either isolated backend."""

from goal_attachment_pair import Attached
from goal_launch_pair import Launch
from goal_lifecycle_pair import Changes
from goal_plan_pair import PlanGoal
from goal_quiet_pair import Quiet
from goal_receipt_pair import Receipts
from goal_switch_pair import Switch
from goal_usage_pair import Usage
from plan_modes_pair import ModeTarget
from task_fixture_pair import run_cases


SIMPLE = {
    "mode": ModeTarget,
    "lifecycle": Changes,
    "receipt": Receipts,
    "quiet": Quiet,
    "usage": Usage,
    "launch": Launch,
    "switch": Switch,
}
SCENARIOS = (*SIMPLE, "adopt-default", "adopt-paused", "adopt-start", "attachment", "unbound")


def factory(root, case):
    if case.startswith("adopt-"):
        target = PlanGoal(root, case.removeprefix("adopt-"))
    elif case in ("attachment", "unbound"):
        target = Attached(root, "file" if case == "attachment" else case)
    else:
        target = SIMPLE[case](root)
    target.require_goals = True
    return target


if __name__ == "__main__":
    run_cases(factory, "fe11_goal_pair.mjs", __doc__, SCENARIOS)
