"""P2-06 F16-035. Read a long search hit in the original Chromium workbench."""

import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from rust_diff import check
from rust_fixture import ACTIVE, ENROLL, success
from test_rust_history_anchors import Anchors, DETAIL, SOURCE
from test_rust_workspace_frames import main, profile


class Reader(Anchors):
    def __init__(self, root):
        super().__init__(root, "preview")
        self.saved = {ACTIVE}

    async def rpc(self, ws, method, p):
        if method == "account/rateLimits/read":
            return {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 20}}}}
        return await super().rpc(ws, method, p)


async def browser(dist, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_history_reader.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        record, _ = await asyncio.wait_for(
            proc.communicate(json.dumps(params, ensure_ascii=False).encode()), timeout=70
        )
        check(proc.returncode == 0, "Chromium search preview")
        return json.loads(record)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def preview(root, binary, dist, port):
    async with (
        Reader(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, database),
    ):
        target = success(await owner.post(ENROLL, json=host.enrollment(False)))["targetId"]
        saved = await browser(dist, url=url, password=password, target=target, thread=ACTIVE, source=SOURCE)
        # Recheck the pre-search position through the second authenticated device
        # after the browser has closed, including its final visibility change.
        base = f"targets/{target}"
        prefs = success(await owner.get(base + "/preferences"))
        params = dict(epoch=prefs["epoch"], scope=prefs["scope"])
        current = success(await owner.get(f"{base}/threads/{ACTIVE}/reading", params=params))
        check(saved == current, "same saved bookmark and revision after closing the browser")
        request = dict(threadId=ACTIVE, turnId="head", itemIds=["hit"])
        check(host.calls(DETAIL) == [request] * 3, "exact item, one native read per chunk")
        check(not host.loaded and not host.calls("thread/resume"), "unloaded history remained asleep")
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
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "empty operation journal")


if __name__ == "__main__":
    main(__doc__, dict(preview=preview))
