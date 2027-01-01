"""One disposable historical thread, a lost resume receipt and no native task.

Select --case list|exact|exceptions|logout|missing|schedule. For the last
two the synthetic POST never reaches the loopback service. H068 is then
a real read for an operation that was not dispatched.
"""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from task_fixture_pair import READS, run_cases

CASES = ("list", "exact", "exceptions", "logout", "missing", "schedule")


class ResumeReceipt(Target):
    def __init__(self, root, case):
        super().__init__(root, "alpha")
        self.expected = case not in {"missing", "schedule"}

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected and self.pending is None
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.saved == {ACTIVE, SAVED}
        assert self.loaded == ({ACTIVE, SAVED} if self.expected else {ACTIVE})
        assert all(frame.get("method") in READS for frame in self.frames)
        resumes = [p["threadId"] for p in self.calls("thread/resume")]
        assert resumes.count(SAVED) == int(self.expected) and set(resumes) <= self.saved


if __name__ == "__main__":
    run_cases(ResumeReceipt, "receipt_resume_pair.mjs", __doc__, CASES)
