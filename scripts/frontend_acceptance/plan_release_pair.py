"""Revalidate a saved, initially idle synthetic thread before pausing its subscription."""

from plan_settings_pair import Config
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import THREAD


class Release(Config):
    saved_checks = 0
    busy = False

    def meta(self, thread):
        return {**super().meta(thread), "path": "/synthetic/session"}

    async def rpc(self, ws, method, params):
        if method == "thread/list" and self.readers and params.get("includedThreadIds") == [ACTIVE]:
            self.saved_checks += 1
            if self.saved_checks == 1:
                return {"data": []}
            if self.saved_checks == 2:
                self.busy = True
        if method == "thread/read" and self.busy and params["threadId"] == ACTIVE:
            self.busy = False
            return {"thread": {**self.meta(ACTIVE), "status": {"type": "active", "activeFlags": []}}}
        count = len(self.calls("thread/goal/get"))
        if method == "thread/goal/get":
            if count == 1:
                return {"goal": {"threadId": SAVED}}
            if count == 2:
                return {"goal": {**THREAD, "status": "active"}}
            if count == 5:
                # The account setting changed since the dialog opened.
                self.enabled = True
                self.version = 1
            if count == 10:
                # The confirmation used an outdated config revision.
                self.version = 2
        if method == "thread/queue/list" and count == 3:
            return {"data": [{"id": "pending"}]}
        if method == "thread/unsubscribe":
            # Simulate a second client keeping the same thread loaded.
            return {"status": "unsubscribed"}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_config(backend, extra=[("thread/unsubscribe", THREAD)])
        if backend == "python":
            assert self.enabled is True and self.version == 2 and not self.busy
            assert len(self.calls("thread/goal/get")) == 12
            assert len(self.calls("thread/queue/list")) == 10
            assert not self.writers and len(self.readers) == 11
            assert len(self.calls("thread/resume")) == 1


if __name__ == "__main__":
    run_single(Release, "plan_release_pair.mjs", __doc__)
