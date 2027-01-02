"""Lose delivery of an actual synthetic batch and recover only its original ordered receipt."""

from catalog_batch_round_pair import COLD, RoundTarget
from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import READS


class LostTarget(RoundTarget):
    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, *COLD} - self.archived
        assert self.archived == (COLD if current else set())
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert not {f.get("method") for f in self.frames} - READS - {"thread/archive", "thread/unsubscribe"}
        rows = self.calls("thread/archive")
        assert len(rows) == len(self.archived) and {q["threadId"] for q in rows} == self.archived


if __name__ == "__main__":
    run_single(LostTarget, "catalog_batch_recovery_pair.mjs", __doc__)
