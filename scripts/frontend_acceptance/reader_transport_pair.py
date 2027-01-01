"""Use an unloaded synthetic row for bounded reads. Never resume it or modify its data."""

from reader_switch_pair import SwitchTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class TransportTarget(SwitchTarget):
    def reject(self, method, params):
        return False

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert any(q["threadId"] == SAVED and "cursor" in q for q in self.calls("thread/turns/list"))
        assert not self.unexpected and not self.responses
        assert not {f.get("method") for f in self.frames} - {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
        }


if __name__ == "__main__":
    run_single(TransportTarget, "reader_transport_pair.mjs", __doc__)
