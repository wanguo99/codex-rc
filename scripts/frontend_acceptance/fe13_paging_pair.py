"""Check the new R52 feedback and explicit recovery on a disposable Python target."""

from catalog_paging_pair import PagedTarget
from single_target import run_single


class PageRecovery(PagedTarget):
    def verify(self, mode):
        super().verify(mode)
        assert mode == "python"
        assert len(self.attempts) == 3


if __name__ == "__main__":
    run_single(PageRecovery, "fe13_paging_pair.mjs", __doc__)
