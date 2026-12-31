"""Isolated, initially idle thread. Never run a command or start an actual task."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED

THREAD = {"threadId": ACTIVE}
READS = {
    "initialize",
    "initialized",
    "account/read",
    "thread/list",
    "thread/loaded/list",
    "thread/read",
    "thread/turns/list",
    "thread/items/list",
    "thread/resume",
    "thread/queue/list",
    "account/rateLimits/read",
    "collaborationMode/list",
    "thread/goal/get",
}


class TaskTarget(Target):
    require_goals = False
    # Configuration-only cases must not inspect a thread goal.
    config_goal_reads = 0
    home = "/synthetic/.codex"
    mode = "default"
    goal = None

    def __init__(self, root):
        super().__init__(root, "alpha")
        self.running = False

    def settings(self):
        return {
            "mode": self.mode,
            "settings": {"model": "fixture", "reasoning_effort": "high", "developer_instructions": None},
        }

    def meta(self, thread):
        return {**super().meta(thread), "model": "fixture", "reasoningEffort": "high"}

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            return {"data": []}
        if method == "thread/goal/get":
            return {"goal": self.goal}
        if method == "thread/queue/list":
            return {"data": []}
        if method == "collaborationMode/list":
            return {"data": [{"mode": "default"}, {"mode": "plan"}]}
        result = await super().rpc(ws, method, params)
        if method == "initialize":
            result.update(userAgent="synthetic/0.180.0", codexHome=self.home)
        if method == "thread/resume":
            result.update(model="fixture", reasoningEffort="high", collaborationMode=self.settings())
        return result

    def verify_scope(self, backend, expected=(), extra_reads=(), *, require_config=False):
        # Check the complete trace in the test process. Failing a websocket
        # handler alone could otherwise hide a rejected or repeated action.
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not self.responses and not self.unexpected
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED} and self.pending is None
        assert all(p == {"refreshToken": False} for p in self.calls("account/read"))
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p == THREAD for p in self.calls("thread/goal/get"))
        assert all(p == {**THREAD, "limit": 1} for p in self.calls("thread/queue/list"))
        changed = [
            (f.get("method"), f.get("params"))
            for f in self.frames
            if f.get("method") not in READS and f.get("method") not in extra_reads
        ]
        if backend == "rust" and not (require_config or self.require_goals):
            assert not changed and not self.calls("thread/goal/get")
        else:
            assert changed == list(expected)
            if require_config:
                assert self.calls("thread/goal/get") == [THREAD] * self.config_goal_reads


class GoalTarget(TaskTarget):
    clock = 100

    async def rpc(self, ws, method, params):
        if method == "thread/goal/set":
            self.clock += 1
            self.goal = {
                "threadId": ACTIVE,
                "status": "active",
                "createdAt": self.clock,
                "tokensUsed": 31,
                "timeUsedSeconds": 5,
                **(self.goal or {}),
                **{k: v for k, v in params.items() if k in ("status", "objective")},
                "updatedAt": self.clock,
            }
            return {"goal": self.goal}
        if method == "thread/goal/clear":
            self.goal = None
            return {"cleared": True}
        return await super().rpc(ws, method, params)


def update(**values):
    return ("thread/goal/set" if values else "thread/goal/clear", {**THREAD, "origin": "user", **values})


def run_cases(factory, script, description, cases, *, active_catalog=False):
    """One isolated target per invocation. Only a fixed case name reaches Node."""
    import argparse
    import asyncio
    import os
    from pathlib import Path
    import tempfile
    from unittest.mock import patch

    from single_target import run

    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--case", choices=cases, default=cases[0])
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with (
        tempfile.TemporaryDirectory(prefix="fe8-") as home,
        patch.dict(os.environ, {"RC_TASK_SCENARIO": args.case}),
    ):
        asyncio.run(
            run(
                Path(home),
                binary,
                args.narrow,
                lambda root: factory(root, args.case),
                script,
                active_catalog=active_catalog,
            )
        )
