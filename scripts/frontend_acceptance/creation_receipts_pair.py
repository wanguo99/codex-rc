"""Reject an ineligible synthetic path, then recover a single blank creation after its receipt is lost."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class CreationTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.created = set()

    def meta(self, thread):
        entry = super().meta(thread)
        if thread in self.created:
            entry["name"] = "Recovered blank"
        return entry

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {"data": [{"model": "planning-sample", "displayName": "Fixture choice"}]}
        if method == "fs/getMetadata" and len(self.calls(method)) == 1:
            return {"isDirectory": True, "isFile": False, "isSymlink": True}
        if method == "thread/start":
            result = await super().rpc(ws, method, params)
            thread = result["thread"]["id"]
            self.created.add(thread)
            return {"thread": self.meta(thread)}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE, *self.created} and self.saved == {ACTIVE, SAVED, *self.created}
        assert len(self.created) == 1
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
            "fs/getMetadata",
            "thread/start",
        }
        steps = []
        for j in self.frames:
            method = j.get("method")
            if method == "thread/list" and j["params"].get("cwd") == "/workspace":
                assert not j["params"]["archived"] and j["params"]["useStateDbOnly"]
                steps.append("lookup")
            if method == "fs/getMetadata":
                assert j["params"] == {"path": "/workspace"}
                steps.append("metadata")
            if method == "thread/start":
                assert j["params"] == {"cwd": "/workspace"}
                steps.append("create")
        assert steps == ["lookup", "metadata", "lookup", "metadata", "create"], steps


if __name__ == "__main__":
    run_single(CreationTarget, "creation_receipts_pair.mjs", __doc__)
