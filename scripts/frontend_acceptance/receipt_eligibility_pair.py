"""Change resume availability from a second, same-device tab during preflight.

The original tab may only read. The peer explicitly resumes the single saved
synthetic thread. No task, delete, archive or account change is allowed.
"""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class PeerResume(Target):
    def __init__(self, root):
        super().__init__(root, "alpha")

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected and self.pending is None
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.saved == self.loaded == {ACTIVE, SAVED}
        assert all(frame.get("method") in READS for frame in self.frames)
        resumes = [p["threadId"] for p in self.calls("thread/resume")]
        assert resumes.count(SAVED) == 1 and set(resumes) <= self.saved


if __name__ == "__main__":
    run_single(PeerResume, "receipt_eligibility_pair.mjs", __doc__)
