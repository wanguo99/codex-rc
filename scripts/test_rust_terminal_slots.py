"""P5-06. Two isolated terminal clients against an echo-only fake tmux server."""

import asyncio
from contextlib import closing
import json
import re
import sqlite3

from rust_diff import check
from test_rust_terminal import terminal
from test_rust_terminal_input import Pane, close, frame, service, start
from test_rust_workspace_frames import main


class Multi(Pane):
    def __init__(self, root):
        super().__init__(root)
        self.kills = []
        self.lose_reply = False
        self.probe_failed = False
        self.probes = 0
        self.killed = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()

    async def control(self, p, script):
        if "list-sessions -F" in script:
            self.probes += 1
            if self.probe_failed:
                p.exit(1)
                return
        if "kill-session" not in script:
            return await super().control(p, script)
        m = re.fullmatch(
            r"exec tmux -L (rc-[0-9a-f]{40})-([1-4]) kill-session -t =rc\2-([a-f0-9]{32})", script
        )
        check(m is not None, "fixed kill shape")
        slot, ident = int(m[2]), m[3]
        check(
            any(
                f"tmux -L {m[1]}-{slot} -f /dev/null attach-session -t =rc{slot}-{ident}"
                in (pty.command or "")
                for pty in self.ptys
            ),
            "authorized instance only",
        )
        self.kills.append((slot, ident))
        if self.instances.get(slot) != ident:
            p.exit(1)
            return
        del self.instances[slot]
        self.killed.set()
        await self.release.wait()
        if self.lose_reply:
            p.close()  # Remote change without an SSH exit status.
        else:
            p.exit(0)


async def attach(ws, body, slot, instance=None):
    ready = await start(ws, body, slot=slot, instance=instance)
    check(
        ready["type"] == "ready"
        and ready["slot"] == slot
        and ready["persistent"]
        and ready["resumed"] == (instance is not None),
        "managed pane",
    )
    ident = ready["instances"][str(slot)]
    check(not instance or ident == instance, "must not replace")
    status = await frame(ws)
    check(
        status["type"] == "status"
        and any(
            row["slot"] == slot and row["instance"] == ident and row["state"] == "idle"
            for row in status["slots"]
        ),
        "own initial slot",
    )
    return ident


async def end(ws, instance):
    await ws.send(json.dumps(dict(type="end", instance=instance)))


async def multi(root, binary, dist, port):
    h = Multi(root)
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, central, _):
        async with terminal(peer, cert) as sibling:
            two = await attach(sibling, body, 2)
            async with terminal(owner, cert) as one:
                first = await attach(one, body, 1)
                check(first != two and len(h.channels) >= 3, "two separate live PTYs and primary")
                await close(one)
            check(h.instances == {1: first, 2: two} and not h.kills, "detach only")
            async with terminal(owner, cert) as wrong:
                await attach(wrong, body, 1, first)
                await end(wrong, two)
                check(
                    await frame(wrong) == dict(type="error", code="frame") and not h.kills, "sibling refused"
                )
            async with terminal(owner, cert) as exact:
                await attach(exact, body, 1, first)
                await end(exact, first)
                ended = await frame(exact)
                check(ended["type"] == "ended" and ended["confirmedAt"] > 0, "confirmed end")
            check(h.instances == {2: two} and h.kills == [(1, first)], "exact single kill")
            async with terminal(owner, cert) as fresh:
                new = await attach(fresh, body, 1)
                check(new != first, "no reused identity")
                async with terminal(peer, cert) as stale:
                    check(
                        await start(stale, body, slot=1, instance=first) == dict(type="error", code="slot"),
                        "old pane refused",
                    )
                h.lose_reply = True
                await end(fresh, new)
                check(await frame(fresh) == dict(type="error", code="unknown"), "missing exit status")
            await sibling.send(b"still-live")
            check(await asyncio.wait_for(sibling.recv(), 4) == b"still-live", "sibling alive")
            await close(sibling)
        check(h.kills == [(1, first), (1, new)] and h.instances == {2: two} and h.created == 3, "no replay")
        with closing(sqlite3.connect(central.as_uri() + "?mode=ro", uri=True)) as db:
            check(
                db.execute("SELECT outcome FROM audit WHERE action='terminal.end'").fetchall()
                == [("success",)],
                "only confirmed end audited",
            )
        check(
            not h.unexpected and h.received == [b"still-live"] and not h.calls("turn/start"),
            "no command input",
        )


async def eof(root, binary, dist, port):
    h = Multi(root)
    h.instances[3] = "a" * 32
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, _, _):
        async with terminal(owner, cert) as ws:
            ident = await attach(ws, body, 3, h.instances[3])
            ws.transport.abort()
            await asyncio.wait_for(ws.wait_closed(), 5)
        check(h.instances == {3: ident} and not h.kills, "browser link loss only detaches")
        for mode in ("present", "unverified", "replacement", "gone"):
            async with terminal(peer, cert) as ws:
                ident = await attach(ws, body, 3, h.instances[3])
                before = h.probes
                if mode == "replacement":
                    h.instances[3] = "b" * 32
                elif mode == "gone":
                    del h.instances[3]
                h.probe_failed = mode == "unverified"
                h.ptys[-1].exit(0)
                try:
                    async with asyncio.timeout(12):
                        frames = [json.loads(raw) async for raw in ws]
                finally:
                    h.probe_failed = False
                check(h.probes == before + 1 and not h.kills, "EOF must rediscover once and never kill")
                if mode == "gone":
                    check(
                        len(frames) == 1 and frames[0]["type"] == "ended" and frames[0]["confirmedAt"] > 0,
                        "confirmed EOF",
                    )
                else:
                    check(not frames, ("no false EOF result", mode, frames))
            if mode == "replacement":
                async with terminal(owner, cert) as stale:
                    check(
                        await start(stale, body, slot=3, instance=ident) == dict(type="error", code="slot"),
                        "old EOF identity rejected",
                    )
        check(not h.instances and not h.created and not h.received and not h.unexpected, "no side effects")


async def replacement(root, binary, dist, port):
    h = Multi(root)
    h.release.clear()
    async with service(h, root, binary, dist, port) as (owner, peer, body, cert, central, _):
        async with terminal(owner, cert) as old:
            first = await attach(old, body, 4)
            await end(old, first)
            await asyncio.wait_for(h.killed.wait(), 6)
            async with terminal(peer, cert) as second:
                new = await attach(second, body, 4)
                h.release.set()
                check((await frame(old))["type"] == "ended", "exact end received")
                check(
                    new != first and h.kills == [(4, first)] and h.instances == {4: new},
                    "replacement retained",
                )
                personal = central.with_name(central.name + ".personal.sqlite3")
                with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
                    check(
                        db.execute("SELECT instance,state FROM thread_terminals WHERE slot=4").fetchall()
                        == [(new, "idle")],
                        "late end cannot overwrite replacement",
                    )
                await close(second)


if __name__ == "__main__":
    main(__doc__, dict(multi=multi, eof=eof, replacement=replacement))
