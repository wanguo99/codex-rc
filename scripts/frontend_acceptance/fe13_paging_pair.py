"""Check the new R52 feedback and explicit recovery against an isolated native peer."""

from catalog_paging_pair import PagedTarget
from single_target import run_single


class PageRecovery(PagedTarget):
    def verify(self, mode):
        super().verify(mode)
        assert mode in {"python", "rust"}
        assert len(self.attempts) == 3


if __name__ == "__main__":
    run_single(PageRecovery, "fe13_paging_pair.mjs", __doc__)
