"""P5-12 F21-116. Delayed order receipts and same-ID read marks in the stock workbench.

--replay-orders replaces the four natural visits with eight timed replays.
Use --case saved-history or --case removed-control to isolate one replay.
"""

import argparse
import asyncio
from functools import partial
import hashlib
import json
from pathlib import Path
import re
import sys

import httpx

from rust_contract import validate
from rust_diff import check, db_snapshot
from rust_fixture import ACTIVE, ENROLL, TURN, eventually, success
from test_rust_chat_controls import READS
from test_rust_control import ControlFixture
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_order import read_views, revisions, version
from test_rust_workspace_frames import main, profile


def seen_asset(dist):
    """Bind coverage to the coordinator shipped in this clean workbench."""
    assets = dist / "assets"
    workspace = list(assets.glob("SessionWorkspace-*.js"))
    preferences = list(assets.glob("sessionPreferences-*.js"))
    check(len(workspace) == 1 and len(preferences) <= 1, "ambiguous preference assets")
    # Earlier builds bundled the preference store in SessionWorkspace.
    script = (preferences or workspace)[0]
    check(
        re.fullmatch(r"(?:sessionPreferences|SessionWorkspace)-[\w-]+\.js", script.name)
        and script.is_file()
        and not script.is_symlink(),
        "invalid preference asset",
    )
    data = script.read_bytes()
    check(b"markSeen" in data, "missing read coordinator")
    return dict(path="/assets/" + script.name, sha256=hashlib.sha256(data).hexdigest())


class ReplyHost(ControlFixture):
    """The two native accounts have the same loaded thread, title and item ID."""

    def __init__(self, root, name):
        super().__init__(root / name)
        self.account = name
        self.loaded = {ACTIVE}
        self.saved = {ACTIVE}
        self.turn_id = TURN
        self.reply = item("answer", text=f"First reply from {name}", completedAtMs=120000)

    def meta(self, thread):
        return super().meta(thread) | dict(
            name="Shared thread", updatedAt=300 if self.account == "alpha" else 200
        )

    async def rpc(self, ws, method, params):
        check(method in READS or method == "thread/resume", ("unexpected native RPC", method))
        if method == "account/rateLimits/read":
            return {"rateLimits": {}}
        if method == "collaborationMode/list":
            return {"data": [{"mode": "default"}]}
        if method == TURNS:
            return {"data": [turn(self.turn_id)]}
        if method == ITEMS:
            return page(self.turn_id, [self.reply])
        if method == "thread/resume":
            check(params["threadId"] == ACTIVE and len(self.calls(method)) == 1, "only initial attachment")
            head = turn(TURN) | dict(itemsView="full", items=[self.reply])
            return dict(thread=self.meta(ACTIVE), initialTurnsPage=dict(data=[head]))
        return await super().rpc(ws, method, params)

    async def prepare(self, owner):
        link = success(await owner.post(ENROLL, json=self.enrollment(False) | dict(label=self.account)))
        self.base = f"targets/{link['targetId']}"
        self.epoch = link["connectionEpoch"]
        check(success(await owner.post(self.base + "/scan"))["total"] == 1, "attached shared thread")
        return link

    async def latest(self, owner):
        async def present():
            catalog = success(await owner.get(self.base + "/active-threads"))
            check(catalog["epoch"] == self.epoch and catalog["loadedIds"] == [ACTIVE], "loaded scope")
            (row,) = catalog["threads"]
            check(row["id"] == ACTIVE and row["attached"] and row["title"] == "Shared thread", "same row")
            if row["lastMessage"] == dict(role="agent", preview=self.reply["text"]):
                return row["lastAgentVersion"]

        result = await eventually(present)
        check(re.fullmatch("[0-9a-f]{24}", result), "server-issued agent version")
        return result

    async def replace_reply(self, owner):
        self.turn_id = "second"
        self.reply = item("another-answer", text="New unread reply", completedAtMs=410000)
        await self.emit("turn/started", turn=dict(id=self.turn_id, status="inProgress", items=[]))
        await self.emit("item/completed", turnId=self.turn_id, item=self.reply)
        await self.emit("turn/completed", turn=dict(id=self.turn_id, status="completed", items=[self.reply]))
        await self.emit("thread/status/changed", status=dict(type="idle"))
        return await self.latest(owner)


async def browser(dist, url, password, owner, hosts, views, versions, outcome, first):
    coordinator = seen_asset(dist)
    script = Path(__file__).with_name("rust_order_seen.mjs").resolve()
    proc = await asyncio.create_subprocess_exec(
        "node", str(script), cwd=dist.parent, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )

    async def send(**data):
        proc.stdin.write(json.dumps(data).encode() + b"\n")
        await proc.stdin.drain()

    async def receive(event):
        check(await proc.stdout.readline() == event.encode() + b"\n", ("Chromium", event))

    try:
        async with asyncio.timeout(60):
            await send(
                origin=url,
                coordinator=coordinator,
                password=password,
                views=views,
                thread=ACTIVE,
                replies=[h.reply["text"] for h in hosts],
                versions=versions,
                outcome=outcome,
                first=first,
            )
            right = hosts[1]
            if outcome == "failed":
                # Another device advances beta's revision after Chromium constructed its order.
                await receive("ordering")
                data = views[1]["data"] | dict(manualOrder=[ACTIVE])
                patch = dict(**version(views[1]), data=data)
                peer = success(await owner.patch(right.base + "/preferences", json=patch))
                check(peer == views[1] | dict(revision=1, data=data), "competing preference edit")
                expected = [views[0], peer]
                await send(ready=True)
            else:
                expected = [
                    dict(
                        v,
                        revision=1,
                        manualRanks={ACTIVE: 1 - i},
                        data=v["data"] | dict(manualOrder=[ACTIVE]),
                    )
                    for i, v in enumerate(views)
                ]
            await receive("read-twice")
            check(await read_views(owner, views) == expected, "only committed edits before delivery")
            committed = expected[::-1]
            if outcome == "newer":
                latest = await right.replace_reply(owner)
                check(latest not in versions, "new native reply changed version")
                await send(preview=right.reply["text"], version=latest)
            elif outcome == "removed":
                check(success(await owner.delete(right.base)) == {"accepted": True}, "remove beta")
                check((await owner.get(right.base + "/preferences")).status_code == 404, "beta inaccessible")
                expected = expected[:1]
                await send(removed=True)
            else:
                await send(ready=True)
            output, _ = await proc.communicate()
            check(proc.returncode == 0, ("Chromium delayed order", outcome))
            receipts = json.loads(output)
            responses = [] if outcome == "failed" else [("session-order", committed)]
            if outcome == "saved":
                data = expected[1]["data"] | dict(seen={ACTIVE: versions[1]})
                expected[1] = expected[1] | dict(revision=2, data=data)
                responses.append((right.base + "/preferences", expected[1]))
            for receipt, (path, snapshot) in zip(receipts, responses, strict=True):
                check(receipt == snapshot, "browser receipts match independent preference snapshots")
                request = httpx.Request("PATCH", url + "/api/v2/" + path)
                validate(httpx.Response(200, json=receipt, request=request))
            return expected
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def exercise(root, binary, dist, port, *, outcome, first):
    check(port not in (7002, 8001), "reserved port")
    async with ReplyHost(root, "alpha").listen() as left, ReplyHost(root, "beta").listen() as right:
        hosts = left, right
        check(all(h.port not in (7002, 8001) for h in hosts), "reserved SSH port")
        (root / "known_hosts").write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        async with profile(root, binary, dist, port) as (owner, password, url, state, central):
            landing = await owner.get(url + "/login")
            check(
                landing.status_code == 200 and landing.content == (dist / "index.html").read_bytes(),
                "stock build",
            )
            links = [await h.prepare(owner) for h in hosts]
            views = await read_views(owner, links)
            for key in ("targetId", "epoch", "scope"):
                check(len({v[key] for v in views}) == 2, ("distinct", key))
            empty = dict(pins=[], manualOrder=[], seen={})
            for view in views:
                check(view["scope"] and view["writable"] and view["revision"] == 0, "fresh views")
                check(view["data"] == empty and not view.get("manualRanks"), "no old order or read marks")
            versions = [await h.latest(owner) for h in hosts]
            check(versions[0] != versions[1], "distinct versions on the same thread ID")
            check(await revisions(owner, state, views) == [0, 0], "fresh counters")
            expected = await browser(dist, url, password, owner, hosts, views, versions, outcome, first)
            check(await read_views(owner, expected) == expected, "independent device sees exact final scopes")
            counts = [v["revision"] for v in expected]
            check(await revisions(owner, state, expected) == counts, "only committed changes published")
            db = db_snapshot(central)
            check(db["orderRevision"] == sum(counts) and db["operations"] == 0, "only expected writes")
        for host in hosts:
            methods = {frame.get("method") for frame in host.frames}
            check(methods <= READS | {"thread/resume"}, ("unexpected native calls", methods - READS))
            check(len(host.auth) == len(host.calls("thread/resume")) == 1, "no reconnect or extra resume")
            check(not host.responses and not host.unexpected and host.loaded == {ACTIVE}, "no native changes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--replay-orders", action="store_true")
    options, remaining = parser.parse_known_args()
    sys.argv[1:] = remaining
    outcomes = ("saved", "newer", "removed", "failed")
    orders = ("history", "control") if options.replay_orders else (None,)
    cases = {
        f"{name}-{first}" if first else name: partial(exercise, outcome=name, first=first)
        for name in outcomes
        for first in orders
    }
    main(__doc__, cases)
