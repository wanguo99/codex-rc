"""P2-07 F16-053/054. Observe real H108 pagination from a stock Chromium client."""

import asyncio
from contextlib import closing
from functools import partial
import json
from pathlib import Path
import sqlite3

from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, SAVED, success
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_history_reader import Reader
from test_rust_workspace_frames import main, profile


class Paging(Reader):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        if case == "switch":
            self.saved.add(SAVED)
        # Each older HTTP page requests up to two preceding turns. Gate the
        # first one of the prefetch and then the one requested near the top.
        self.holds = {1, 3} if case == "scroll" else ({1} if case != "partial" else set())
        self.paused = asyncio.Queue()
        self.proceed = asyncio.Event()
        self.visits = []

    async def rpc(self, ws, method, p):
        if method == TURNS:
            if p["threadId"] == SAVED:
                return {"data": [turn("replacement")]}
            n = int(p.get("cursor") or 0)
            last = {"scroll": 5, "partial": 1, "failed": 2, "switch": 2}[self.case]
            check(0 <= n <= last, "turn metadata position")
            return {"data": [turn("turn-" + str(n))], "nextCursor": str(n + 1) if n < last else None}
        if method != ITEMS:
            return await super().rpc(ws, method, p)
        check(ws in self.readers, "history client")
        name = p.get("turnId")
        if not name:
            return {"data": []}
        if name == "replacement":
            return page(name, [item("replacement", text="Other saved thread")])
        n = int(name.removeprefix("turn-"))
        start = int(p.get("cursor") or 0)
        if start == 0:
            self.visits.append(n)
        if n in self.holds:
            self.holds.remove(n)
            self.proceed.clear()
            self.paused.put_nowait(n)
            await self.proceed.wait()
            if self.case == "failed":
                await ws.close(code=1011)
                return {}
        count = (31 if self.case == "partial" else 15) if n == 0 else 7
        end = min(start + p["limit"], count)
        data = [
            item("message-" + str(i), "userMessage", content=[dict(type="text", text=f"Turn {n} row {i}")])
            for i in range(count - 1 - start, count - 1 - end, -1)
        ]
        return page(name, data, str(end) if end < count else None)


async def browser(host, dist, **data):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_history_prefetch.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(70):

            def send(value):
                proc.stdin.write(json.dumps(value).encode() + b"\n")

            expected = sorted(host.holds)
            send(data | dict(scenario=host.case, thread=ACTIVE, other=SAVED))
            for n in expected:
                check(await proc.stdout.readline() == b"wait\n", "reached browser gate")
                check(await asyncio.wait_for(host.paused.get(), 8) == n, "correct older page waiting")
                send("held")
                check(await proc.stdout.readline() == b"release\n", "browser released native page")
                host.proceed.set()
                send("released")
            check(await proc.wait() == 0, "Chromium pagination")
    finally:
        host.proceed.set()
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def run(root, binary, dist, port, *, case):
    async with (
        Paging(root, case).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, database),
    ):
        target = success(await owner.post(ENROLL, json=host.enrollment(False)))["targetId"]
        await browser(host, dist, url=url, password=password, target=target)
        expected = {"scroll": list(range(6)), "partial": [0, 1], "failed": [0, 1, 1, 2], "switch": [0, 1]}
        check(host.visits == expected[case], ("native page starts", host.visits))
        check(not host.loaded and not host.calls("thread/resume"), "saved history remained unloaded")
        check(
            not host.responses
            and not host.unexpected
            and not any(
                host.calls(method)
                for method in ("thread/start", "turn/start", "turn/steer", "turn/interrupt")
            ),
            "unexpected native operation",
        )
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "no operation records")


if __name__ == "__main__":
    main(__doc__, {case: partial(run, case=case) for case in ("scroll", "partial", "failed", "switch")})
