"""SFTP mkdir and one blank thread in a disposable synthetic target. Never start a turn."""

from contextlib import asynccontextmanager
import os
from unittest.mock import patch

import asyncssh

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

FIRST = "/workspace/selected"
NEXT = FIRST + "/key-entry"
LOST = NEXT + "/unconfirmed"


class WriteTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.created = {}
        self.made = []

    @asynccontextmanager
    async def listen(self):
        original = asyncssh.SFTPServer.mkdir

        def observe(server, path, attrs):
            # The chroot is owned by this single temporary SSH peer.
            self.made.append(os.fsdecode(path))
            return original(server, path, attrs)

        async with super().listen() as host:
            with patch.object(asyncssh.SFTPServer, "mkdir", observe):
                yield host

    def meta(self, thread):
        result = super().meta(thread)
        if thread in self.created:
            result.update(cwd=self.created[thread], name="Verified empty thread")
        return result

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {"data": []}
        if method == "thread/start":
            result = await super().rpc(ws, method, params)
            thread = result["thread"]["id"]
            self.created[thread] = params["cwd"]
            return {"thread": self.meta(thread)}
        return await super().rpc(ws, method, params)

    def verify(self, _mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.made == [FIRST, NEXT, LOST]
        assert self.loaded == {ACTIVE, *self.created} and self.saved == {ACTIVE, SAVED, *self.created}
        assert all(q["threadId"] in self.loaded for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert not {j.get("method") for j in self.frames} - {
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
            "model/list",
            "thread/start",
            "fs/getMetadata",
        }
        assert (self.file_root / LOST.lstrip("/")).is_dir()
        assert list(self.created.values()) == [LOST]
        operations = [
            (j["method"], j["params"])
            for j in self.frames
            if j.get("method") in ("fs/getMetadata", "thread/start")
        ]
        assert operations == [("fs/getMetadata", {"path": LOST}), ("thread/start", {"cwd": LOST})]


if __name__ == "__main__":
    run_single(WriteTarget, "directory_writes_pair.mjs", __doc__)
