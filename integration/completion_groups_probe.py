"""Rust-only 007 interaction. There is no desktop answer, notification sink or external target."""

import asyncio
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory

from interaction_pair import InteractionTarget
from rust_fixture import TURN
from single_target import run

PAIR = "completion_groups_pair.mjs"


class RustCompletion(InteractionTarget):
    phases = ("observe", "resolve", "complete", "finish")
    completions = 0

    async def stage(self, action):
        assert action == self.phases[len(self.steps)]
        assert self.clients and not self.responses
        self.steps.append(action)
        if action == "observe":
            assert self.pending and self.pending["id"] == 42 and self.running
        elif action == "resolve":
            await self.resolve()
        elif action == "complete":
            assert self.pending is None and self.running
            self.running = False
            frame = dict(id=TURN, status="completed", items=[])
            for _ in range(2):
                assert self.clients
                await self.emit("turn/completed", turn=frame)
                self.completions += 1
        else:
            assert self.pending is None and not self.running and self.completions == 2

    def verify(self, mode):
        assert mode == "rust" and not self.running and self.completions == 2
        self.verify_exchange(self.phases, [])
        print(
            "TERMINAL "
            + json.dumps(
                dict(emitted=self.completions, webAnswers=len(self.responses), replays=self.replays),
                sort_keys=True,
            ),
            flush=True,
        )


if __name__ == "__main__":
    binary = Path.cwd() / "completion-rust"
    if not (
        __debug__
        and os.geteuid()
        and os.environ["HOME"] == os.environ["TMPDIR"] == "/r"
        and {dev for _, dev in socket.if_nameindex()} == {"lo"}
        and Path(__file__).resolve() == Path.cwd() / "scripts/frontend_acceptance/completion_groups_probe.py"
        and binary.is_file()
        and binary == binary.resolve()
        and sys.argv[1:] in ([], ["--narrow"])
    ):
        raise SystemExit("Use the private 007 runner")
    os.umask(0o077)
    with TemporaryDirectory(prefix="completion-") as directory:
        asyncio.run(run(Path(directory), binary, bool(sys.argv[1:]), RustCompletion, PAIR))
