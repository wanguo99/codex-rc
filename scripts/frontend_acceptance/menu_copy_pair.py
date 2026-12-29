"""Verify menu copy actions with an in-page sink, no terminal or system clipboard."""

from list_preferences_pair import PreferencesTarget
from single_target import run_single


class CopyTarget(PreferencesTarget):
    def verify(self, mode, *, require_archive=False):
        super().verify(mode, require_archive=require_archive)
        assert all(c == "/usr/bin/id -u" for c in self.commands)


if __name__ == "__main__":
    run_single(CopyTarget, "menu_copy_pair.mjs", __doc__)
