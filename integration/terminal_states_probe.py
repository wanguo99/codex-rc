"""In-memory ASGI terminal status checks. Run only via terminal_states.py."""

import asyncio
from contextlib import nullcontext
import json
import os
from pathlib import Path
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
from uuid import UUID


ORIGIN = "https://fixture.invalid"
PROTOCOL = "codex-rc-terminal-v1"
RESULTS = {}


class Clock:
    """Only terminal.monitor's sleep and monotonic read use the synthetic clock."""

    def __init__(self):
        self.now = 0
        self.schedule = []
        self.ticks = []
        self.parked = asyncio.Event()
        self.tasks = []

    def __getattr__(self, attr):
        return getattr(asyncio, attr)

    def create_task(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.append(task)
        return task

    async def sleep(self, seconds):
        assert seconds == 1
        if not self.schedule:
            self.parked.set()
            await asyncio.Future()
        self.now = self.schedule.pop(0)
        self.ticks.append(self.now)
        await asyncio.sleep(0)


class Transport:
    """No sockets, commands or PTYs. The read-only stream blocks or signals a transport error."""

    def __init__(self, broken):
        self.broken = broken
        self.closed = []

    async def create_process(self, command, **kwargs):
        assert command is None and kwargs["term_size"] == (80, 24)
        return Obj(stdout=self)

    async def read(self, size):
        assert size == 32768
        if self.broken:
            raise OSError
        await asyncio.Future()

    def close(self):
        self.closed.append("close")

    async def wait_closed(self):
        self.closed.append("wait")


class Channel:
    """An ASGI peer with a synthetic identity. No network, cookies or terminal input."""

    def __init__(self, app, clock, owner, page, action):
        self.clock = clock
        self.messages = asyncio.Queue()
        self.started = asyncio.Event()
        self.frames = []
        self.events = []
        body = dict(type=action, pageId=str(UUID(int=page)), targetId="target", threadId="thread", epoch="e")
        if action == "open":
            body.update(cols=80, rows=24, defaultDirectory=True)
        scope = dict(
            type="websocket",
            asgi={"version": "3.0", "spec_version": "2.4"},
            scheme="wss",
            path="/api/v2/terminal",
            query_string=b"",
            headers=[(b"origin", ORIGIN.encode())],
            subprotocols=[PROTOCOL, "device." + owner.device_id],
            state={"fixture_owner": owner},
        )
        self.messages.put_nowait({"type": "websocket.connect"})
        self.messages.put_nowait({"type": "websocket.receive", "text": json.dumps(body)})
        self.task = asyncio.create_task(app(scope, self.messages.get, self.send))
        self.task.add_done_callback(lambda _: self.started.set())

    async def send(self, message):
        self.events.append(message["type"])
        if message["type"] == "websocket.accept":
            assert message["subprotocol"] == PROTOCOL
        elif message["type"] == "websocket.send":
            self.frames.append((self.clock.now, json.loads(message["text"])))
            self.started.set()
        else:
            assert message["type"] == "websocket.close" and message["code"] == 1000

    async def finish(self, *, close=False):
        if close:
            self.messages.put_nowait({"type": "websocket.receive", "text": '{"type":"close"}'})
        await asyncio.wait_for(self.task, 3)
        payloads = ["websocket.send"] * len(self.frames)
        assert self.events == ["websocket.accept", *payloads, "websocket.close"]
        return [data for _, data in self.frames]


class States(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from fastapi import FastAPI
        from codex_rc.server import terminal

        self.assertEqual((terminal.IDLE, terminal.PROTOCOL), (1800, PROTOCOL))
        self.app = FastAPI()
        self.clock = Clock()
        self.peers = []
        self.transports = []
        self.audited = []
        self.dials = 0
        self.restricted = self.host_error = self.broken = False
        self.binding = Obj(username="user", address="fixture.invalid", port=22, windows=False)
        self.ready = dict(type="ready", user="user", host="fixture.invalid", port=22, windows=False, cwd=None)
        registry = Obj(
            repo=Obj(db=nullcontext, audit=lambda _, act, code, target: self.audited.append((act, code))),
            resolve=lambda *args, **kwargs: self.binding,
            terminal_restricted=lambda *_: self.restricted,
        )

        async def read_scope(thread):
            self.assertEqual(thread, "thread")
            return Obj(state=Obj(metadata={}))

        async def identity(*, fresh, allow_accountless):
            self.assertTrue(fresh and allow_accountless)
            return ("simulated", "account")

        entry = Obj(
            usage=Obj(account_identity=identity, observed_account_scope=lambda: "simulated:account"),
            manager=Obj(epoch="e", read_scope=read_scope, validate_read=lambda _: None),
        )
        connections = Obj(
            registry=registry,
            closing=False,
            reader=lambda *_: entry,
            saved_restore_revisions=lambda *args, **kwargs: (1, None),
        )
        auth = Obj(
            identity=lambda owner: owner, requires_password_change=lambda _: False, limit=lambda _: None
        )
        config = Obj(ssh_terminal_enabled=True, origins={ORIGIN}, database=Path("/r/unused"))
        placeholder = object()

        async def connect(binding, material):
            self.assertIs(binding, self.binding)
            self.assertIs(material, placeholder)
            self.dials += 1
            if self.host_error:
                raise terminal.asyncssh.HostKeyNotVerifiable("synthetic")
            stream = Transport(self.broken)
            self.transports.append(stream)
            return stream

        self.enterContext(
            patch.multiple(
                terminal,
                asyncio=self.clock,
                monotonic=lambda: self.clock.now,
                session_token=lambda ws: ws.scope["state"]["fixture_owner"],
                read_vault_key=lambda _: placeholder,
                CredentialVault=lambda *_: Obj(load_password=lambda *args, **kwargs: placeholder),
                open_pinned_ssh=connect,
            )
        )
        terminal.install_terminal(self.app, config, auth, connections)

    async def asyncTearDown(self):
        pending = [p.task for p in self.peers if not p.task.done()]
        for task in pending:
            task.cancel()
        await asyncio.gather(*(p.task for p in self.peers), return_exceptions=True)
        self.assertFalse(pending)
        self.assertTrue(all(task.done() for task in self.clock.tasks))
        self.assertTrue(all(t.closed == ["close", "wait"] for t in self.transports))
        frames = [pair for p in self.peers for pair in p.frames]
        RESULTS[self._testMethodName] = dict(
            peers=len(self.peers),
            simulatedConnects=self.dials,
            released=len(self.transports),
            errors=sum(data["type"] == "error" for _, data in frames),
            warningAt=[when for when, data in frames if data["type"] == "idle"],
            timeoutAt=[when for when, data in frames if data.get("code") == "idle"],
            ticks=self.clock.ticks,
        )

    async def channel(self, owner=1, page=1, action="open"):
        peer = Channel(self.app, self.clock, Obj(user_id=owner, device_id="fixture"), page, action)
        self.peers.append(peer)
        await asyncio.wait_for(peer.started.wait(), 3)
        if not peer.frames:
            await peer.task
            self.fail("Missing status frame")
        return peer

    async def close_ready(self, peer):
        self.assertEqual(await peer.finish(close=True), [self.ready])

    async def refused(self, code, *, action="open", owner=1, page=1):
        peer = await self.channel(owner, page, action)
        self.assertEqual(await peer.finish(), [{"type": "error", "code": code}])
        if code != "capacity":
            event = "terminal.inspect" if action == "inspect" else "terminal.close"
            self.assertEqual(self.audited[-1], (event, code))

    async def test_notice(self):
        self.clock.schedule = [1739, 1740, 1741, 1799]
        peer = await self.channel()
        await asyncio.wait_for(self.clock.parked.wait(), 3)
        self.assertEqual(peer.frames, [(0, self.ready), (1740, {"type": "idle"})])
        self.assertFalse(peer.task.done())
        await peer.finish(close=True)
        self.assertEqual(self.audited, [("terminal.open", "success"), ("terminal.close", "closed")])

    async def test_timeout(self):
        self.clock.schedule = [1739, 1740, 1741, 1799, 1800]
        peer = await self.channel()
        await peer.finish()
        self.assertEqual(
            peer.frames,
            [(0, self.ready), (1740, {"type": "idle"}), (1800, {"type": "error", "code": "idle"})],
        )
        self.assertEqual(self.audited[-1], ("terminal.close", "idle"))
        await self.close_ready(await self.channel())

    async def test_capacity(self):
        # In-memory peers exercise duplicate pages, four per owner and 32 in total.
        active = [await self.channel()]
        await self.refused("capacity")
        active.extend([await self.channel(page=n) for n in range(2, 5)])
        await self.refused("capacity", page=5)
        for owner in range(2, 9):
            active.extend([await self.channel(owner, n) for n in range(1, 5)])
        self.assertEqual(self.dials, 32)
        await self.refused("capacity", owner=9)
        self.assertEqual(self.dials, 32)
        await self.close_ready(active.pop())
        active.append(await self.channel(owner=9))
        for peer in active:
            await self.close_ready(peer)
        self.assertEqual(self.audited.count(("terminal.open", "success")), 33)
        self.assertEqual(self.audited.count(("terminal.close", "closed")), 33)

    async def test_restricted(self):
        self.restricted = True
        await self.refused("restricted")
        self.assertEqual(self.dials, 0)
        self.restricted = False
        await self.close_ready(await self.channel())

    async def test_platform(self):
        self.binding.windows = True
        await self.refused("platform", action="inspect")
        self.assertEqual(self.dials, 0)
        self.binding.windows = False
        await self.close_ready(await self.channel())

    async def test_host(self):
        self.host_error = True
        await self.refused("host")
        self.assertFalse(self.transports)
        self.host_error = False
        await self.close_ready(await self.channel())

    async def test_connection(self):
        self.broken = True
        peer = await self.channel()
        self.assertEqual(await peer.finish(), [self.ready, {"type": "error", "code": "connection"}])
        self.assertEqual(self.audited[-1], ("terminal.close", "connection"))
        self.broken = False
        await self.close_ready(await self.channel())


def main():
    if Path.home() != Path("/r") or os.geteuid() == 0 or not __debug__:
        raise SystemExit("Use terminal_states.py in a private sandbox")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(States)
    names = [case._testMethodName for case in suite]
    result = unittest.TestResult()
    suite.run(result)
    assert result.testsRun == len(set(names)) == len(names) and not result.skipped
    verdict = dict.fromkeys(names, "ok")
    for kind, rows in (("failure", result.failures), ("error", result.errors)):
        for case, _ in rows:
            verdict[case._testMethodName] = kind
    report = {
        name: dict(status=status, **({"counts": RESULTS[name]} if status == "ok" else {}))
        for name, status in verdict.items()
    }
    print(json.dumps(report, sort_keys=True))
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
