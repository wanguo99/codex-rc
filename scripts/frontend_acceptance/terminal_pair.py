"""Pair the default off switch or Python WSS with a strictly in-memory terminal.

Use --simulation temporary, persistent or revoked for Python only.
The stock deployment, device checks, scope validation and WebSocket bridge run.
No terminal connection, process, PTY, tmux or executable input is provided.
"""

import argparse
import asyncio
from contextlib import ExitStack
from dataclasses import replace
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from codex_rc.server import terminal, terminal_status
from codex_rc.server.web import create_app
from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run


class Link:
    """Deliberately has no run, shell or process creation methods."""

    closed = False

    def close(self):
        self.closed = True

    async def wait_closed(self):
        return


class Sink:
    """Count one harmless byte per explicit gesture. Never buffer or log input."""

    def __init__(self):
        self.stdin = self
        self.stdout = asyncio.StreamReader()
        self.count = 0
        self.invalid = False

    def write(self, data):
        self.count += 1
        if data != b"k":
            self.invalid = True
        self.stdout.feed_data(b"ACK\r\n")

    async def drain(self):
        return

    def change_terminal_size(self, cols, rows):
        if not (2 <= cols <= 500 and 1 <= rows <= 300):
            self.invalid = True


class TerminalTarget(Target):
    def __init__(self, home, simulation):
        super().__init__(home, "alpha")
        self.simulation = simulation
        self.links = []
        self.sinks = []
        self.spaces = set()
        self.slots = {}
        self.requests = []
        self.ended = 0
        self.invalid = False

    def require(self, condition):
        if not condition:
            self.invalid = True
            raise AssertionError("Unexpected terminal fixture state")

    async def connect(self, binding, credential):
        self.require(self.simulation != "off" and credential is not None)
        self.require(binding.address == "127.0.0.1" and binding.port == self.port)
        self.require(binding.username == self.login and not binding.windows)
        link = Link()
        self.links.append(link)
        return link

    async def discover(self, link, namespace):
        self.require(link in self.links and not link.closed)
        self.spaces.add(namespace)
        return None if self.simulation == "temporary" else self.slots.copy()

    async def attach(self, link, body, cwd, windows, managed=None):
        self.require(link in self.links and not link.closed and not windows)
        self.require(body.threadId == ACTIVE and cwd == self.cwd and not body.defaultDirectory)
        self.require(2 <= body.cols <= 500 and 1 <= body.rows <= 300)
        self.requests.append((body.slot, bool(body.instance)))
        if managed:
            self.require(self.simulation in ("persistent", "revoked") and managed.slot == 1)
            self.require(managed.existing == bool(self.slots) and body.instance == self.slots.get(1))
            self.slots[1] = managed.instance
        else:
            self.require(self.simulation == "temporary")
        process = Sink()
        self.sinks.append(process)
        return process, cwd, None

    async def foreground(self, managed, link):
        self.require(
            link in self.links and not link.closed and self.slots.get(managed.slot) == managed.instance
        )
        return "idle"

    async def finish(self, managed, link):
        self.require(
            link in self.links and not link.closed and self.slots.get(managed.slot) == managed.instance
        )
        self.ended += 1
        self.slots.clear()

    def verify(self, mode):
        assert self.auth and self.paths and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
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
        assert all(p.get("threadId") == ACTIVE for p in self.calls("thread/resume"))
        assert not self.invalid and not self.unexpected and not self.responses
        assert all(link.closed for link in self.links)
        assert set(self.slots) == ({1} if self.simulation == "revoked" else set())
        assert all(not process.invalid for process in self.sinks)
        counts = [process.count for process in self.sinks]
        if self.simulation == "off":
            assert not self.links and not self.requests and not counts and not self.spaces
            return
        assert mode == "python" and len(self.spaces) == 1
        if self.simulation in ("temporary", "revoked"):
            assert len(self.links) == 1 and self.requests == [(0, False)] and counts == [1] and not self.ended
        else:
            assert len(self.links) == 5 and self.requests == [(0, False), (1, True), (1, True)]
            assert counts == [1, 0, 1] and self.ended == 1


async def exercise(home, binary, narrow, simulation):
    host = TerminalTarget(home / "alpha", simulation)

    async def finish(managed, link):
        await host.finish(managed, link)

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"FE9_FIXTURE": simulation}))
        if simulation != "off":
            assert binary is None

            def enable(config):
                return create_app(replace(config, ssh_terminal_enabled=True))

            stack.enter_context(patch("runtime_pair_targets.create_app", enable))
        for obj, key, value in (
            (terminal, "open_pinned_ssh", host.connect),
            (terminal, "start_pty", host.attach),
            (terminal, "discover", host.discover),
            (terminal_status, "discover", host.discover),
            (terminal_status, "foreground", host.foreground),
            (terminal.Managed, "end", finish),
        ):
            stack.enter_context(patch.object(obj, key, value))
        await run(home, binary, narrow, lambda _: host, "terminal_pair.mjs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--rust-binary", type=Path)
    backend.add_argument("--simulation", choices=("temporary", "persistent", "revoked"), default="off")
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe9-") as folder:
        asyncio.run(exercise(Path(folder), binary, args.narrow, args.simulation))
