"""Reusable isolated terminal probes. Keep only byte counts and state, never input or output."""

import argparse
import asyncio
from contextlib import asynccontextmanager, ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
from time import monotonic
from unittest.mock import patch

from codex_rc.server import terminal, terminal_status
from codex_rc.server.web import create_app
from rust_fixture import ACTIVE, SAVED
from single_target import run
from terminal_pair import TerminalTarget


class Counts:
    """No executable, echo, history, command parsing or clipboard exists in this sink."""

    def __init__(self):
        self.stdin = self
        self.stdout = asyncio.StreamReader()
        self.sizes = []
        self.count = 0
        self.total = 0
        self.invalid = False

    def write(self, data):
        self.invalid |= not isinstance(data, bytes) or not 1 <= len(data) <= 65536
        self.count += 1
        self.total += len(data)

    async def drain(self):
        return

    def change_terminal_size(self, cols, rows):
        self.invalid |= not (2 <= cols <= 500 and 1 <= rows <= 300)
        self.sizes.append((cols, rows))


class BrowserTerminal(TerminalTarget):
    """The inherited fake SSH link has no run or process method."""

    kind = "temporary"
    phases = ()
    dual = False

    def __init__(self, home, enabled):
        super().__init__(home, self.kind if enabled else "off")
        # Only the explicitly dual-session fixture starts both synthetic
        # threads as loaded. No test may promote unloaded history by resuming it.
        self.initial = {ACTIVE, SAVED} if self.dual and enabled else {ACTIVE}
        self.loaded = self.initial.copy()
        self.steps = []
        self.offset = 0

    @asynccontextmanager
    async def listen(self):
        endpoint = self.root / "fixture.sock"
        async with super().listen(), await asyncio.start_unix_server(self.inspect, path=endpoint):
            with patch.dict(os.environ, {"RC_TERMINAL_FIXTURE": str(endpoint)}):
                yield self

    async def inspect(self, reader, writer):
        try:
            step = (await asyncio.wait_for(reader.readline(), 4)).decode().strip()
            if step != "counts":
                self.require(self.simulation != "off" and self.phases[len(self.steps) :][:1] == (step,))
                self.steps.append(step)
                await self.advance(step)
            stats = [(s.count, s.total, len(s.sizes)) for s in self.sinks]
            writer.write(json.dumps(stats).encode("ascii"))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def advance(self, step):
        self.require(False)

    async def finish(self, managed, link):
        self.require(False)

    def clock(self):
        return monotonic() + self.offset

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == self.initial and self.saved == {ACTIVE, SAVED}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        allowed = {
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
        assert {f.get("method") for f in self.frames} <= allowed
        assert all(q.get("threadId") in self.initial for q in self.calls("thread/resume"))
        assert not self.invalid and not self.unexpected and not self.responses
        assert all(link.closed for link in self.links)
        assert all(not sink.invalid for sink in self.sinks)
        if self.simulation == "off":
            assert (
                not self.links and not self.requests and not self.spaces and not self.slots and not self.sinks
            )
            assert not self.steps and not self.ended
            return
        assert mode == "python" and tuple(self.steps) == self.phases
        self.finish_checks()

    def finish_checks(self):
        raise NotImplementedError


async def exercise(home, factory, script, args, binary):
    host = factory(home / "alpha", args.simulation)

    async def finish(managed, link):
        await host.finish(managed, link)

    def enable(config):
        return create_app(replace(config, ssh_terminal_enabled=True))

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"FE9_FIXTURE": host.simulation}))
        if args.simulation:
            assert binary is None
            stack.enter_context(patch("runtime_pair_targets.create_app", enable))
        # Replace the terminal bridge dependencies before starting any server.
        # The Codex fixture is a distinct, fixed synthetic StreamLocal peer.
        for obj, key, value in (
            (terminal, "open_pinned_ssh", host.connect),
            (terminal, "start_pty", host.attach),
            (terminal, "discover", host.discover),
            (terminal_status, "discover", host.discover),
            (terminal_status, "foreground", host.foreground),
            (terminal.Managed, "end", finish),
            (terminal, "monotonic", host.clock),
        ):
            stack.enter_context(patch.object(obj, key, value))
        stack.enter_context(patch("terminal_pair.Sink", Counts))
        await run(home, binary, args.narrow, lambda _: host, script)


def run_probe(factory, script, description):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulation", action="store_true", help="Python only, in-memory terminal")
    mode.add_argument("--off", action="store_true", help="Python with terminals disabled")
    mode.add_argument("--rust-binary", type=Path, help="Rust with terminals disabled")
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe9-probe-") as directory:
        asyncio.run(exercise(Path(directory), factory, script, args, binary))
