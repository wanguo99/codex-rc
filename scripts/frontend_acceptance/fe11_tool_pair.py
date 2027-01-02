"""Exercise complete H071/H072 against a synthetic, in-memory config on either service."""

from plan_settings_pair import SettingChanges
from task_fixture_pair import run_cases


class ToolChanges(SettingChanges):
    require_config = True


if __name__ == "__main__":
    run_cases(ToolChanges, "fe11_tool_pair.mjs", __doc__, ("workspace", "connection"))
