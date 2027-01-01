"""Check both menu arrays after an ordinary settings save on a disposable service."""

from plan_target import PlanTarget
from single_target import run_single


class MenuTarget(PlanTarget):
    def verify(self, _mode):
        self.verify_reads()
        assert self.calls("thread/items/list")


if __name__ == "__main__":
    run_single(MenuTarget, "fe13_menus_pair.mjs", __doc__)
