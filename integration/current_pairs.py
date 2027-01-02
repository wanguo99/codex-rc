"""Apply FE13 browser expectations to the real Rust service, reusing the strict native verifiers."""

from pathlib import Path
import sys

from catalog_paging_pair import PagedTarget
from delivery_preflight_pair import Qualification
from preference_races_pair import RaceTarget
from prompts_pair import PromptTarget
from single_target import run_single


class RustPreference(RaceTarget):
    """Reuse the read-only target checks with the real Rust service."""

    def verify(self, mode):
        super().verify(mode)
        assert mode == "rust" and not self.unexpected


class RustPrompts(PromptTarget):
    # Reject the old single-turn fallback. Current services fetch at most four items.
    require_item_clock = True

    def verify(self, mode):
        assert mode == "rust"
        super().verify(mode)


class RustHistory(PagedTarget):
    def verify(self, mode):
        assert mode == "rust"
        super().verify(mode)
        assert len(self.attempts) == 3


class RustDetached(Qualification):
    def __init__(self, home):
        super().__init__(home, active=False)

    def verify(self, mode):
        assert mode == "rust"
        super().verify(mode)


if __name__ == "__main__":
    if not __debug__ or "--rust-binary" not in sys.argv or "--" in sys.argv:
        raise SystemExit("Requires an isolated Rust binary and Python assertions")
    case = sys.argv.pop(1)
    target, page = {
        "prompts-current": (RustPrompts, "fe13_prompt_pair.mjs"),
        "history": (RustHistory, "fe13_paging_pair.mjs"),
        "detached": (RustDetached, "fe13_detached_pair.mjs"),
        "preference-timeout": (RustPreference, "fe13_preference_pair.mjs"),
    }[case]
    path = Path("scripts/frontend_acceptance") / page
    run_single(target, path.resolve(strict=True), __doc__)
