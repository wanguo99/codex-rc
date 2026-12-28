"""P2-08 F16-060. Exercise the real reader budget over a private synthetic SSH target."""

import asyncio
from contextlib import closing
from functools import partial
import json
from pathlib import Path
import sqlite3

from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, success
from test_rust_history_merge import LiveHistory
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_reading_position import SETTINGS
from test_rust_workspace_frames import main, profile


def message(ident, size):
    return item(ident, "userMessage", content=[dict(type="text", text=ident + " " + "读" * size)])


class Window(LiveHistory):
    def __init__(self, root, case):
        super().__init__(root, case)
        self.saved = {ACTIVE}
        self.pages = []

    def snapshot(self):
        marker = item("anchor", text="Reading anchor\n\n" + "已加载内容。\n\n" * 45)
        return turn("current") | dict(itemsView="full", items=[marker])

    async def rpc(self, ws, method, p):
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 20}}}}
        if method == "thread/items/read":
            check(
                ws in self.readers and p == dict(threadId=ACTIVE, turnId="current", itemIds=["anchor"]),
                "attachment timing only",
            )
            return {"data": []}
        if method == TURNS:
            n = int(p.get("cursor") or 0)
            check(0 <= n <= 50, "bounded synthetic history")
            if n % 2:
                self.pages.append((n + 1) // 2)
            return {
                "data": [turn(f"part-{n}" if n else "current")],
                "nextCursor": str(n + 1) if n < 50 else None,
            }
        if method != ITEMS:
            return await super().rpc(ws, method, p)
        check(ws in self.readers, "scoped read channel")
        name = p.get("turnId")
        if not name:
            return {"data": []}
        if name == "current":
            return page(name, self.snapshot()["items"])
        start = int(p.get("cursor") or 0)
        end = min(15, start + p["limit"])
        rows = [message("row-" + str(i), 2220) for i in range(start, end)]
        return page(name, rows, str(end) if end < 15 else None)

    async def live_update(self):
        # Only native notifications can extend the live tail. No UI injection.
        count = 22000 if self.mode == "top" else 8
        rows = [message("incoming-" + str(i), count) for i in range(3)]
        await self.notify("turn/completed", turn=turn("incoming") | dict(itemsView="full", items=rows))


async def browser(host, dist, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_history_trim_reader.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(125):
            proc.stdin.write(json.dumps(params | dict(scenario=host.mode, thread=ACTIVE)).encode() + b"\n")
            check(await proc.stdout.readline() == b"live\n", "reader did not reach the live boundary")
            await host.live_update()
            check(await proc.wait() == 0, "Chromium trim check")
            return int(await proc.stdout.readline())
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def run(root, binary, dist, port, *, case):
    async with (
        Window(root, case).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, database),
    ):
        # Keep every retained row mounted. Placeholder virtualization must not
        # be mistaken for dropping a complete page from the display model.
        success(
            await owner.put(
                "appearance", json=dict(revision=0, settings=SETTINGS | {"renderAllMessages": True})
            )
        )
        target = success(await owner.post(ENROLL, json=host.enrollment(False)))
        success(await owner.post("targets/" + target["targetId"] + "/scan"))
        reloaded = await browser(
            host, dist, url=url, password=password, target=target["targetId"], epoch=target["connectionEpoch"]
        )
        last = 20 if case == "top" else 22
        check(host.pages == [*range(1, last + 1), reloaded], ("only explicitly requested pages", host.pages))
        check(
            len(host.auth) == len(host.calls("thread/resume")) == 1 and host.loaded == {ACTIVE},
            "original attachment only",
        )
        check(
            not host.responses
            and not host.unexpected
            and not any(
                host.calls(method)
                for method in ("thread/start", "turn/start", "turn/steer", "turn/interrupt")
            ),
            ("unexpected native operation", host.unexpected, len(host.responses)),
        )
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "no operation receipt")


if __name__ == "__main__":
    main(__doc__, {c: partial(run, case=c) for c in ("top", "middle")})
