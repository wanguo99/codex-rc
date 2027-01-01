"""Read-only lifecycle authorization checks. Never forward a mutation or deletion."""

from list_preferences_pair import PreferencesTarget
from single_target import run_single


class Permissions(PreferencesTarget):
    def verify(self, mode):
        super().verify(mode)
        assert not self.unexpected and not self.pending
        assert all(command == "/usr/bin/id -u" for command in self.commands)


if __name__ == "__main__":
    run_single(Permissions, "receipt_permissions_pair.mjs", __doc__)
