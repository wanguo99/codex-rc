"""P2-10. Two Chromium workbenches sharing one real HTTPS/SSH fixture across short and long WSS outages."""

import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, SAVED, success
from test_rust_active_catalog import Directory
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_workspace_frames import count, main, profile


class Live(Directory):
    def __init__(self, root):
        super().__init__(root)
        self.loaded.add(SAVED)
        self.running = True
        self.latest = {ACTIVE: 0, SAVED: 0}

    @staticmethod
    def reply(thread, index):
        # Deliberately share turn/item IDs across two different threads.
        text = ("Live message " if thread == ACTIVE else "Private message ") + str(index)
        if not index:
            text += "\n\nSynthetic reading anchor." * 40
        return item(f"answer-{index}", text=text)

    async def rpc(self, ws, method, params):
        if method == "thread/resume":
            self.primary = ws
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 20}}}}
        if method == TURNS:
            index = int(params.get("cursor") or self.latest[params["threadId"]])
            row = turn(f"turn-{index}")
            if self.running and params["threadId"] == ACTIVE:
                row["status"] = "inProgress"
            return {"data": [row], "nextCursor": str(index - 1) if index else None}
        if method == ITEMS:
            thread = params["threadId"]
            name = params.get("turnId") or f"turn-{self.latest[thread]}"
            return page(name, [self.reply(thread, int(name.removeprefix("turn-")))])
        return await super().rpc(ws, method, params)

    async def advance(self, thread):
        async def notify(method, **fields):
            await self.primary.send(json.dumps({"method": method, "params": dict(threadId=thread, **fields)}))

        if self.running and thread == ACTIVE:
            self.running = False
            await notify(
                "turn/completed",
                turn=dict(id="turn-0", status="completed", items=[self.reply(thread, 0)]),
            )
        self.latest[thread] += 1
        index = self.latest[thread]
        name = f"turn-{index}"
        reply = self.reply(thread, index)
        await notify("turn/started", turn=dict(id=name, status="inProgress", items=[]))
        await notify("item/started", turnId=name, item=reply | {"text": ""})
        await notify("item/agentMessage/delta", turnId=name, itemId=reply["id"], delta=reply["text"])
        await notify("item/completed", turnId=name, item=reply)
        await notify("turn/completed", turn=dict(id=name, status="completed", items=[reply]))


async def browsers(dist, host, params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_live_reconnect.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(85):
            proc.stdin.write(json.dumps(params).encode() + b"\n")
            # Each notification batch waits for the preceding turn to be visible
            # in the uninterrupted browser. No timing assumption about coalescing.
            steps = ["both"]
            for missed in (1, 6):
                steps.extend(["offline", *(["advance"] * missed), "online"])
            for step in [*steps, "private", "advance", "done"]:
                check(await proc.stdout.readline() == (step + "\n").encode(), ("browser barrier", step))
                if step in {"both", "offline", "online"}:
                    await count(host.client, 1 if step == "offline" else 2)
                if step in {"both", "advance", "private"}:
                    await host.advance(SAVED if step == "private" else ACTIVE)
                proc.stdin.write(b"ok\n")
                await proc.stdin.drain()
            check(await proc.wait() == 0, "browser validation")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def reconnect(root, binary, dist, port):
    async with (
        Live(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, path),
    ):
        record = success(await owner.post(ENROLL, json=host.enrollment(False)))
        target = record["targetId"]
        host.client, host.epoch, host.base = owner, record["connectionEpoch"], "targets/" + target
        await host.scan()
        await host.active(host.loaded)
        expected = sorted((ACTIVE, SAVED))
        check(host.attached() == expected, "one attach per loaded thread")
        await browsers(
            dist,
            host,
            dict(url=url, password=password, target=target, epoch=host.epoch, active=ACTIVE, other=SAVED),
        )
        await count(owner, 0)
        check(host.latest == {ACTIVE: 9, SAVED: 1}, "expected synthetic turns")
        check(len(host.auth) == 1 and host.attached() == expected, "WSS reconnect reused SSH attachments")
        check(
            not host.responses
            and not host.unexpected
            and not any(
                host.calls(op) for op in ("thread/start", "turn/start", "turn/steer", "turn/interrupt")
            ),
            ("unexpected native action", host.unexpected),
        )
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "journal remained empty")


if __name__ == "__main__":
    main(__doc__, dict(reconnect=reconnect))
