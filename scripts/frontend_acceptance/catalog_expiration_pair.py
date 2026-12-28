"""Only the disposable browser session can expire. No native write is permitted."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import READS


class ExpiringTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.saved = {ACTIVE}

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == self.saved == {ACTIVE}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] and not p["archived"] for p in self.calls("thread/list"))
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert {f.get("method") for f in self.frames} <= READS | {"thread/unsubscribe"}


if __name__ == "__main__":
    run_single(ExpiringTarget, "catalog_expiration_pair.mjs", __doc__)
