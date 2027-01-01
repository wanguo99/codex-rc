"""Real empty and restored WSS subscriptions for archive and drawer navigation."""

import sys

from notice_mute_pair import TicketTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_access_pair import ARCHIVED
from transcript_pair import ReaderTarget


class Drawer(TicketTarget):
    expected = ["issue"]


class Archive(ReaderTarget):
    def meta(self, thread):
        row = super().meta(thread)
        if thread == ARCHIVED:
            row.update(name="alpha archived", status={"type": "notLoaded"})
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params["archived"]:
            wanted = params.get("includedThreadIds", [ARCHIVED])
            return {"data": [self.meta(ARCHIVED)] if ARCHIVED in wanted else []}
        if method in ("thread/items/list", "thread/turns/list") and params["threadId"] == ARCHIVED:
            return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
        assert any(p["archived"] for p in self.calls("thread/list")) == (mode == "python")
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert not self.responses and not any(f.get("method", "").startswith("turn/") for f in self.frames)
        assert not any(
            self.calls(m) for m in ("thread/start", "thread/delete", "thread/archive", "thread/name/set")
        )


if __name__ == "__main__":
    run_single(Drawer if "--narrow" in sys.argv else Archive, "subscription_switch_pair.mjs", __doc__)
