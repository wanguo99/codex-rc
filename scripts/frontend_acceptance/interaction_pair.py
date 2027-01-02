"""Two independent browsers, one synthetic running thread and one pinned local SSH endpoint.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/interaction_pair.py
Optionally use --narrow for a touch peer or --rust-binary PATH with the identical frontend/dist.
"""

import asyncio
from contextlib import asynccontextmanager
import os
from unittest.mock import patch

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, approval, question
from single_target import run_single

READS = {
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
}
EXPECTED = [
    {"id": 42, "result": {"decision": "decline"}},
    {"id": "request-question", "result": {"answers": {"value": {"answers": ["Second"]}}}},
]
STEPS = (
    "replay",
    "declined",
    "ask",
    "answered",
    "original",
    "revision",
    "cancel",
    "expire",
    "resolved",
    "final",
)


def revised(prompt, ident="changed"):
    request = question()
    request["id"] = ident
    request["params"]["itemId"] = ident
    request["params"]["questions"][0]["question"] = prompt
    return request


class InteractionTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.saved = {ACTIVE}
        self.pending = approval()
        self.pending["params"]["command"] = "synthetic approval label"
        self.steps = []
        self.errors = []
        self.replays = 0

    async def rpc(self, ws, method, params):
        if method not in READS or params.get("threadId", ACTIVE) != ACTIVE:
            self.errors.append("unexpected request")
            return {}
        if method == "thread/resume" and self.pending:
            self.replays += 1
        return await super().rpc(ws, method, params)

    async def stage(self, action):
        # Recheck the complete response log at every barrier. A failed assertion
        # inside a WebSocket callback alone cannot fail the parent subprocess.
        assert action == STEPS[len(self.steps)]
        count = 0 if action == "replay" else 1 if action in {"declined", "ask"} else 2
        assert self.responses == EXPECTED[:count]
        self.steps.append(action)
        if action in {"declined", "answered", "final"}:
            assert self.pending is None
        elif action in {"cancel", "resolved"}:
            assert self.pending["id"] == ("changed" if action == "cancel" else "expired")
            await self.resolve()
        else:
            if action == "ask":
                self.pending = question()
            elif action == "original":
                self.pending = revised("Initial draft?")
            elif action == "revision":
                self.pending = revised("Revised draft?")
            elif action == "expire":
                self.pending = revised("Retired question?", "expired")
            assert self.pending
            await self.broadcast(self.pending)

    async def barrier(self, reader, writer):
        # Only fixed stage names travel over this private test pipe.
        try:
            action = await asyncio.wait_for(reader.readline(), 5)
            await self.stage(action.decode("ascii").strip())
            writer.write(b"ok")
        except Exception:
            self.errors.append("stage")
            writer.write(b"failed")
        finally:
            writer.close()
            await writer.wait_closed()

    @asynccontextmanager
    async def listen(self):
        pipe = self.root / "steps.sock"
        async with super().listen(), await asyncio.start_unix_server(self.barrier, path=pipe, limit=32):
            pipe.chmod(0o600)
            with patch.dict(os.environ, {"RC_TEST_INTERACTION_PIPE": str(pipe)}):
                yield self

    def verify(self, mode):
        self.verify_exchange(STEPS, EXPECTED)

    def verify_exchange(self, steps, expected):
        assert tuple(self.steps) == steps and not self.errors and not self.unexpected
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)
        assert self.replays and self.loaded == self.saved == {ACTIVE}
        assert self.pending is None
        assert self.responses == expected
        for frame in self.frames:
            if "method" in frame:
                assert frame["method"] in READS
                assert frame.get("params", {}).get("threadId", ACTIVE) == ACTIVE


if __name__ == "__main__":
    run_single(InteractionTarget, "interaction_pair.mjs", __doc__)
