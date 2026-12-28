"""Real common-directory reads and isolated validation of three invalid delivery copies."""

from common_paths_pair import CommonTarget
from plan_target import READS
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class CommonValidation(CommonTarget):
    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert not self.responses and not self.unexpected
        assert all(p["currentAccountOnly"] and not p["archived"] for p in self.calls("thread/list"))
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert self.pages == [None, self.continuation, self.continuation, None, None, None, None]
        assert {f.get("method") for f in self.frames} <= READS | {"model/list"}


if __name__ == "__main__":
    run_single(CommonValidation, "common_validation_pair.mjs", __doc__)
