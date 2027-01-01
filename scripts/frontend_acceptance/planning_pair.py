"""Pair plans, paused goals, settings and read-only quota with one synthetic target."""

import asyncio
from contextlib import asynccontextmanager
import os
from time import time
from unittest.mock import patch

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, CHILD, SAVED, TURN, metadata
from single_target import run_single


STEPS = [{"step": "核对输入", "status": "completed"}, {"step": "核对结果", "status": "inProgress"}]
OBJECTIVE = "合成暂停目标"
MODEL = {"threadId": ACTIVE, "model": "demo-next", "effort": "high"}
PROFILE = {"threadId": ACTIVE, "permissions": "fixture-next"}
CREATE = {"threadId": ACTIVE, "objective": OBJECTIVE, "status": "paused", "origin": "user"}
CLEAR = {"threadId": ACTIVE, "origin": "user"}


class PlanningTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.goal = None
        self.settings = {"modelProvider": "fixture", "model": "demo", "effort": "low"}
        self.steps = []
        self.changed_at = None

    @asynccontextmanager
    async def listen(self):
        # Node can trigger only the two fixed synthetic notifications below.
        # The private socket is not a browser route and carries no credentials.
        path = self.root / "plan.sock"
        async with super().listen(), await asyncio.start_unix_server(self.notify, path=path):
            with patch.dict(os.environ, {"RC_PLAN_FIXTURE_SOCKET": str(path)}):
                yield self

    async def notify(self, reader, writer):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            if line == b"steps\n" and not self.steps:
                await self.emit("turn/plan/updated", turnId=TURN, plan=STEPS)
                # A delta on the same ordered channel provides a browser barrier.
                await self.append(" stage")
            elif line == b"account\n" and self.steps == [b"steps\n"]:
                self.changed_at = len(self.frames)
                self.account = "changed"
                await self.broadcast({"method": "account/updated", "params": {"reason": "login"}})
            else:
                return
            self.steps.append(line)
            writer.write(b"ok")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    def meta(self, thread):
        return {
            **super().meta(thread),
            **self.settings,
            "reasoningEffort": self.settings["effort"],
        }

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            return {"data": []}
        if method == "collaborationMode/list":
            return {"data": []}
        if method == "account/rateLimits/read":
            reset = int(time()) + 3600
            return {
                "rateLimits": {
                    "limitId": "codex",
                    "limitName": "配对额度",
                    "primary": {"usedPercent": 25, "windowDurationMins": 300, "resetsAt": reset},
                    "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": reset + 604800},
                }
            }
        if method == "model/list":
            model = "demo-next" if params.get("cursor") else "demo"
            item = {
                "id": model,
                "model": model,
                "displayName": "Next" if model == "demo-next" else "Current",
                "defaultReasoningEffort": "medium" if model == "demo-next" else "low",
                "supportedReasoningEfforts": [{"reasoningEffort": key} for key in ("low", "medium", "high")],
            }
            if params.get("cursor"):
                return {"data": [item]}
            return {"data": [item, {"model": "hidden", "hidden": True}], "nextCursor": "more-models"}
        if method == "permissionProfile/list":
            if params.get("cursor"):
                return {"data": [{"id": "fixture-next", "allowed": True}]}
            return {"data": [{"id": "restricted", "allowed": False}], "nextCursor": "more-profiles"}
        if method == "thread/settings/update":
            if params == MODEL:
                self.settings.update(model=params["model"], effort=params["effort"])
            elif params == PROFILE:
                self.settings["activePermissionProfile"] = {"id": "fixture-next"}
            await self.emit("thread/settings/updated", threadSettings=self.settings)
            return {}
        if method == "thread/goal/get":
            return {"goal": self.goal}
        if method == "thread/goal/set" and params == CREATE:
            self.goal = {
                "threadId": ACTIVE,
                "objective": OBJECTIVE,
                "status": "paused",
                "updatedAt": 100,
                "timeUsedSeconds": 5,
                "tokensUsed": 7,
            }
            return {"goal": self.goal}
        if method == "thread/goal/clear" and params == CLEAR:
            self.goal = None
            return {"cleared": True}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        # Check complete recordings here. A server callback exception alone may
        # only close a socket, and a UI retry could hide the initial failure.
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.responses and not self.unexpected
        assert self.steps == [b"steps\n", b"account\n"]
        assert self.changed_at and self.account == "changed"
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        writes = {"thread/settings/update", "thread/goal/set", "thread/goal/clear"}
        reads = {
            "initialize",
            "initialized",
            "account/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/turns/list",
            "thread/items/list",
            "thread/resume",
            "collaborationMode/list",
            "account/rateLimits/read",
            "thread/goal/get",
            "model/list",
            "permissionProfile/list",
        }
        assert all(frame.get("method") in reads | writes for frame in self.frames)
        assert not any(frame.get("method") in writes for frame in self.frames[self.changed_at :])
        if mode == "rust":
            assert not any(
                self.calls(key)
                for key in writes
                | {"model/list", "permissionProfile/list", "account/rateLimits/read", "thread/goal/get"}
            )
            return
        assert self.calls("account/rateLimits/read") == [{}]
        assert self.calls("thread/goal/set") == [CREATE] and self.calls("thread/goal/clear") == [CLEAR]
        assert self.goal is None and self.calls("thread/goal/get")
        assert all(p == {"threadId": ACTIVE} for p in self.calls("thread/goal/get"))
        models = {"includeHidden": False, "limit": 100, "modelProvider": "fixture"}
        assert self.calls("model/list") == [models, {**models, "cursor": "more-models"}]
        profiles = {"cwd": "/workspace", "limit": 100}
        assert self.calls("permissionProfile/list") == [profiles, {**profiles, "cursor": "more-profiles"}] * 3
        assert self.calls("thread/settings/update") == [MODEL, PROFILE]
        # The final selection must be validated again against the live cwd
        # between the two settings writes, independent of the dialog catalog.
        pos = [
            index
            for index, frame in enumerate(self.frames)
            if frame.get("method") == "thread/settings/update"
        ]
        events = [
            frame["method"]
            for frame in self.frames[pos[0] + 1 : pos[1]]
            if frame["method"] in {"thread/read", "permissionProfile/list"}
        ]
        assert events[-4:] == [
            "thread/read",
            "permissionProfile/list",
            "permissionProfile/list",
            "thread/read",
        ]


class FamilyTarget(PlanningTarget):
    """First list is empty, refresh adds one child and a row without lineage."""

    def queries(self):
        return [p for p in self.calls("thread/list") if "ancestorThreadId" in p]

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "ancestorThreadId" in params:
            if len(self.queries()) == 1:
                return {"data": []}
            child = metadata(CHILD)
            child.update(
                agentNickname="合成子项",
                status={"type": "systemError"},
                source={"subAgent": {"thread_spawn": {"parent_thread_id": ACTIVE, "depth": 1}}},
            )
            return {"data": [self.meta(SAVED), child]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        super().verify(mode)
        # H084 must re-validate the lineage after both H088 list reads.
        queries = self.queries()
        assert len(queries) == (3 if mode == "python" else 0)
        for p in queries:
            assert p["ancestorThreadId"] == ACTIVE and p["currentAccountOnly"] is True
            assert p["archived"] is False and p["limit"] == 100 and "subAgentThreadSpawn" in p["sourceKinds"]
        # Empty turns never require fetching items or attaching this child.
        child_calls = [
            (frame["method"], frame["params"])
            for frame in self.frames
            if frame.get("params", {}).get("threadId") == CHILD
        ]
        first = {
            "threadId": CHILD,
            "sortDirection": "desc",
            "limit": 1,
            "itemsView": "notLoaded",
            "cursor": None,
        }
        assert child_calls == ([("thread/turns/list", first)] if mode == "python" else [])


if __name__ == "__main__":
    run_single(FamilyTarget, "planning_pair.mjs", __doc__)
