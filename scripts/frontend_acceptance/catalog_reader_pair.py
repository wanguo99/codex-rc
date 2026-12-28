"""Select approved synthetic rows by click, tap, Enter and Space. Never restore a cold thread."""

from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import TaskTarget


class Selection(TaskTarget):
    def verify(self, mode):
        self.verify_scope(mode, extra_reads=("thread/unsubscribe",))
        assert self.calls("thread/resume") and self.loaded == {ACTIVE}
        assert {p["threadId"] for p in self.calls("thread/turns/list")} == {ACTIVE, SAVED}
        assert all(p["currentAccountOnly"] and not p["archived"] for p in self.calls("thread/list"))
        assert not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(Selection, "catalog_reader_pair.mjs", __doc__)
