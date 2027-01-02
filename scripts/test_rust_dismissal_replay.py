"""P3-06. Real HTTPS and synthetic SSH history, without any live session input."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from codex_rc.async_questions import AsyncQuestion
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, TURN, eventually, login, success
from test_rust_accounts import rotate
from test_rust_async_cards import Stream
from test_rust_confirmation import Channel

ITEM = dict(
    id="replay",
    type="agentMessage",
    text="synthetic",
    delivery="async",
    questions=[dict(title="Dismissed"), dict(title="Visible")],
)


class Replay(Stream):
    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            return {"data": [dict(turnId=TURN, item=ITEM)]}
        return await super().rpc(ws, method, params)


async def exercise(t, peer, database):
    host = t.host
    account = host.account
    a, b = [c.key for c in AsyncQuestion.cards_from_item(ACTIVE, ITEM)]

    async def visible(keys):
        for client in (peer, t.client):
            rows = success(await client.get(t.interactions))["pending"]
            check([c["key"] for c in rows] == keys, ("history visibility", len(rows), len(keys)))
        return rows

    async def attach(keys):
        before = len(host.calls("thread/items/list"))
        await t.attach()
        check(len(host.calls("thread/items/list")) > before, "missing history read")
        return await visible(keys)

    async def switch(identity, keys):
        host.loaded.clear()
        await t.switch(identity)
        return await attach(keys)

    async def detach():
        host.loaded.discard(ACTIVE)
        await host.inject(dict(method="thread/closed", params=dict(threadId=ACTIVE)))

        async def gone():
            return not success(await t.client.get(t.thread(0) + "/control"))["thread"]["attached"]

        await eventually(gone)

    first, _ = await attach([a, b])
    url = t.interactions + "/" + a + "/responses"
    body = t.body(contextVersion=first["dismissVersion"], dismiss=True)
    check(success(await t.client.post(url, json=body))["state"] == "confirmed", "close")
    await visible([b])
    await switch(account, [b])
    # Wait for an added sibling so that the assertion cannot race replay.
    group = dict(ITEM, questions=[*ITEM["questions"], dict(title="Barrier")])
    await host.emit("item/completed", turnId=TURN, item=group)

    async def delivered():
        rows = success(await t.client.get(t.interactions))["pending"]
        return any(c["questions"][0]["question"] == "Barrier" for c in rows)

    await eventually(delivered)
    await visible([b, AsyncQuestion.cards_from_item(ACTIVE, group)[2].key])
    await detach()
    personal = database.with_name(database.name + ".personal.sqlite3")
    with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
        check(db.execute("PRAGMA journal_mode").fetchone()[0] != "wal", "exclusive fixture lock")
        db.execute("BEGIN EXCLUSIVE")
        try:
            await attach([a, b])
        finally:
            db.rollback()
    await detach()
    await attach([b])
    await switch("synthetic-other", [a, b])
    await switch(account, [b])
    result = success(await t.client.patch(t.base, json=dict(expectedRevision=1, label="Revision two")))
    check(result["configRevision"] == 2, "binding revision")
    check(success(await t.client.get(t.base + "/status"))["connectionEpoch"] == t.epoch, "epoch changed")
    await detach()
    await attach([a, b])
    with closing(sqlite3.connect(personal.as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("SELECT count(*) FROM thread_dismissals").fetchone()[0] == 1, "record replaced")
    check(
        not host.responses and not any(host.calls(m) for m in ("turn/start", "turn/steer", "turn/interrupt")),
        "unexpected native operation",
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Replay(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, database):
            async with login(url, cert.parent, initial) as actor:
                secret = secrets.token_urlsafe(24)
                await rotate(actor, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                    await exercise(Channel(actor, host, None, link), peer, database)
    print("PASS", "Rust" if binary else "Python", "scoped history, replay and storage failure")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
