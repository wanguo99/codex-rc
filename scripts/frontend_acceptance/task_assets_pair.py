"""Observe independent task-panel and plan-release asset requests. No native writes."""

from plan_settings_pair import Config
from task_fixture_pair import run_cases


class Assets(Config):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case

    def verify(self, mode):
        if self.case == "panel":
            self.verify_scope(mode)
            assert not self.readers
        else:
            self.verify_config(mode)
            if mode == "python":
                assert len(self.readers) == 1
        assert not self.writers


if __name__ == "__main__":
    run_cases(Assets, "task_assets_pair.mjs", __doc__, ("loaded", "panel", "release"))
