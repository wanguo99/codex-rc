"""P5-07. Inventory is read-only and must never stall an interactive pane."""

import asyncio
from contextlib import closing
import json
import sqlite3
from time import monotonic

from rust_diff import check
from test_rust_terminal import terminal
from test_rust_terminal_input import close, frame, service, start
from test_rust_terminal_slots import Multi
from test_rust_workspace_frames import main


class Observed(Multi):
    def __init__(self, root):
        super().__init__(root)
        self.waiting = asyncio.Event()
        self.allow = asyncio.Event()
        self.allow.set()
        self.entered = []
        self.foreground = []
        self.broken = False
        self.hold_panes = False

    async def control(self, p, script):
        if "list-sessions -F" in script:
            self.entered.append(monotonic())
            self.waiting.set()
            await self.allow.wait()
        if "list-panes -s" in script:
            self.foreground.append(monotonic())
            if self.hold_panes:
                self.waiting.set()
                await self.pane_gate.wait()
            if self.broken:
                p.exit(1)
                return
        return await super().control(p, script)


async def one_shot(root, binary, dist, port):
    h = Observed(root)
    h.instances[2] = "a" * 32
    async with service(h, root, binary, dist, port) as (owner, _, body, cert, _, _):
        check(not h.probes and not h.ptys, "no automatic connection")
        async with terminal(owner, cert) as ws:
            request = {k: body[k] for k in ("threadId", "targetId", "epoch")}
            result = await start(ws, request, type="inspect")
            check(result["type"] == "inventory" and len(result["slots"]) == 1, "one response")
            row = result["slots"][0]
            check(
                row["slot"] == 2 and row["state"] == "idle" and row["instance"] == h.instances[2], "one-shot"
            )
            async with asyncio.timeout(5):
                check(not [m async for m in ws], "connection closed after inventory")
        check(
            h.probes == 1 and len(h.foreground) == 1 and not h.ptys and not h.received and not h.kills,
            "read only",
        )
        check(not h.calls("thread/resume") and not h.unexpected, "no attachment")


async def observe(root, binary, dist, port):
    h = Observed(root)
    h.instances[2] = "a" * 32
    async with service(h, root, binary, dist, port) as (owner, _, body, cert, central, _):
        async with terminal(owner, cert) as ws:

            async def echo(value):
                await ws.send(value)
                check(await asyncio.wait_for(ws.recv(), 2) == value, "interactive during slow probe")

            async def wait():
                await asyncio.wait_for(h.waiting.wait(), 4)
                h.waiting.clear()

            async def inspect():
                await ws.send(json.dumps({"type": "inspect"}))

            h.hold_panes = True
            # Hold only the initial foreground read. Discovery is still needed before ready.
            h.instances[1] = "b" * 32
            h.pane_gate = asyncio.Event()
            ready = await start(ws, body, slot=1, instance=h.instances[1])
            check(ready["type"] == "ready" and ready["inspect"], "inspect negotiated")
            await wait()
            await echo(b"during-initial")
            h.pane_gate.set()
            initial = await frame(ws)
            check(
                initial["type"] == "status" and initial["state"] == "idle" and len(initial["slots"]) == 2,
                "initial",
            )
            h.hold_panes = False
            h.waiting.clear()
            h.active = True
            h.allow.clear()
            await inspect()
            await wait()
            for _ in range(4):
                await inspect()
            await echo(b"during-refresh")
            h.allow.set()
            result = await frame(ws)
            check(
                result["type"] == "inventory" and all(row["state"] == "active" for row in result["slots"]),
                "foreground",
            )
            check(len(result["slots"]) == 2 and h.probes == 2, "one combined refresh")
            h.active = False
            h.probe_failed = True
            for _ in range(4):
                await inspect()
            await echo(b"during-cooldown")
            check(await frame(ws) == dict(type="inventory", slots=None), "probe error retained")
            check(len(h.entered) == 3 and h.entered[-1] - h.entered[-2] >= 1.0, "coalesced cooldown")
            h.probe_failed = False
            before = len(h.foreground)
            idle = await frame(ws)
            check(
                idle["type"] == "status" and idle["state"] == "idle" and idle["confirmedAt"] > 0,
                "short task completed",
            )
            check(len(h.foreground) == before + 1, "only attached foreground")
            h.broken = True
            failed = await frame(ws)
            check(
                failed == dict(type="status", state="unknown", confirmedAt=idle["confirmedAt"]),
                "retain known clock",
            )
            personal = central.with_name(central.name + ".personal.sqlite3")
            with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
                saved = db.execute("SELECT state,confirmed_at FROM thread_terminals WHERE slot=1").fetchall()
                check(saved == [("idle", idle["confirmedAt"])], "unknown is not a write")
            h.broken = False
            h.active = True
            recovered = await frame(ws)
            check(
                recovered["state"] == "active" and recovered["confirmedAt"] > idle["confirmedAt"], "recovered"
            )
            check(
                h.foreground[-1] - h.foreground[-2] >= 7.9 and h.foreground[-2] - h.foreground[-3] >= 3.9,
                "slower unknown retries",
            )
            await echo(b"after-recovery")
            await close(ws)
        check(len(h.ptys) == 1 and h.probes == 3 and not h.kills and not h.unexpected, "no extra connections")
        check(
            b"".join(h.received) == b"during-initialduring-refreshduring-cooldownafter-recovery",
            "exactly typed bytes",
        )


if __name__ == "__main__":
    main(__doc__, dict(one_shot=one_shot, observe=observe))
