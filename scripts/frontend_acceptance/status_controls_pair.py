"""Exercise the status strip and its dialogs on a single synthetic, read-only device."""

from planning_pair import PlanningTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

READS = {
    "initialize",
    "initialized",
    "account/read",
    "account/rateLimits/read",
    "thread/loaded/list",
    "thread/list",
    "thread/read",
    "thread/turns/list",
    "thread/items/list",
    "thread/resume",
    "thread/goal/get",
    "collaborationMode/list",
    "model/list",
    "permissionProfile/list",
}
BRANCH = "fixture/" + "long-topic-" * 10 + "end"


class StatusTarget(PlanningTarget):
    def __init__(self, home):
        super().__init__(home)
        self.settings["activePermissionProfile"] = {"id": "fixture-current"}

    def meta(self, thread):
        return {**super().meta(thread), "gitInfo": {"branch": BRANCH}}

    async def rpc(self, ws, method, params):
        if method not in READS:
            self.unexpected.append(method)
            return {}
        result = await super().rpc(ws, method, params)
        # The resume result exposes the current permission profile at its root.
        if method == "thread/resume":
            result.update(self.settings, reasoningEffort=self.settings["effort"])
        if method == "model/list":
            if not params.get("cursor"):
                result["data"][0]["serviceTiers"] = [{"id": "priority", "name": "Fast"}]
            else:
                result["data"].append(
                    {
                        "id": "limited",
                        "model": "limited",
                        "displayName": "Limited",
                        "defaultReasoningEffort": "medium",
                        "supportedReasoningEfforts": [{"reasoningEffort": "low"}],
                    }
                )
        if method == "permissionProfile/list":
            if not params.get("cursor"):
                result["data"].append({"id": "fixture-current", "allowed": True})
            else:
                result["data"][0]["description"] = "Synthetic profile for the next turn"
                result["data"].append({"id": "fixture-other", "allowed": True})
        return result

    def check_scope(self, mode, writes=()):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected and not self.steps
        assert self.pending is None and self.account == "alpha"
        allowed = READS | ({"thread/settings/update"} if writes else set())
        assert all(frame.get("method") in allowed for frame in self.frames)
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert self.calls("thread/settings/update") == list(writes)
        if mode == "rust":
            assert not any(
                self.calls(key) for key in ("model/list", "permissionProfile/list", "account/rateLimits/read")
            )
            return
        assert self.calls("account/rateLimits/read") == [{}]
        for name, params, cursor in (
            ("model/list", {"includeHidden": False, "limit": 100, "modelProvider": "fixture"}, "more-models"),
            ("permissionProfile/list", {"cwd": "/workspace", "limit": 100}, "more-profiles"),
        ):
            calls = self.calls(name)
            assert calls and len(calls) % 2 == 0
            assert calls == [params, {**params, "cursor": cursor}] * (len(calls) // 2)

    def verify(self, mode):
        self.check_scope(mode)


if __name__ == "__main__":
    run_single(StatusTarget, "status_controls_pair.mjs", __doc__)
