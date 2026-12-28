"""P3-03. Synthetic archive, selection and rejection receipts on both backends."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_preflight import Operations


class Family(Operations):
    def __init__(self, root):
        super().__init__(root)
        self.second = str(uuid4())

    async def rpc(self, ws, method, params):
        if (
            method == "thread/list"
            and self.related
            and params.get("attachedToThreadId") == self.threads[0]
            and params["archived"]
        ):
            check(params.get("currentAccountOnly") and params.get("useStateDbOnly"), "hidden side scope")
            return {"data": [dict(self.meta(self.side), id=self.second)]}
        return await super().rpc(ws, method, params)


def batch(t, action, ids):
    items = [dict(threadId=i, operationId=str(uuid4())) for i in ids]
    return dict(batchId=str(uuid4()), connectionEpoch=t.epoch, confirmed=True, action=action, items=items)


async def check_archive(t):
    h = t.host
    first, busy, last = h.threads[3:6]
    path = t.base + "/batch"
    body = batch(t, "archive", [first, busy, last])
    invalid = [dict(body["items"][0], archived=True)]
    for bad in (dict(body, confirmed=False), dict(body, items=invalid)):
        check((await t.client.post(path, json=bad)).status_code == 422, "unconfirmed or mixed archive")
    check(not h.calls("thread/archive"), "invalid batch dispatched")
    h.current[busy] = "external"
    result = success(await t.client.post(path, json=body))
    states = [r["state"] for r in result["items"]]
    check(states == ["confirmed", "rejected", "confirmed"], ("per-member archive", states))
    check(h.calls("thread/archive") == [dict(threadId=i) for i in (first, last)], "busy archive dispatched")
    check(success(await t.client.get(t.base + "/batches/" + body["batchId"])) == result, "ordered receipts")
    del h.current[busy]

    async def history(archived):
        page = success(await t.client.get(t.base + "/threads", params=dict(archived=archived)))
        return {r["id"] for r in page["threads"]}

    check(await history(True) == {first, last} and busy in await history(False), "archived projection")
    denied = success(await t.client.post(t.thread(4) + "/unarchive", json=t.body()))
    check(denied["state"] == "rejected", "non-archive restored")
    restore = t.body()
    for _ in range(2):
        check(
            success(await t.client.post(t.thread(3) + "/unarchive", json=restore))["state"] == "confirmed",
            "restore",
        )
    check(h.calls("thread/unarchive") == [dict(threadId=first)], "restore replayed")
    check(await history(True) == {last} and first in await history(False), "history not restored")
    restore_batch = batch(t, "unarchive", [last, busy])
    restore_batch["items"][0]["archived"] = True
    check((await t.client.post(path, json=restore_batch)).status_code == 422, "mixed restoration")
    restore_batch["items"].pop()
    restored = success(await t.client.post(path, json=restore_batch))
    check(
        restored["items"][0]["state"] == "confirmed"
        and h.calls("thread/unarchive") == [dict(threadId=i) for i in (first, last)],
        "batch restore",
    )
    check(not await history(True) and last in await history(False), "batch restore missing")
    check(
        success(await t.client.get(t.base + "/batches/" + restore_batch["batchId"])) == restored,
        "restore receipts",
    )
    check(
        not any(h.calls(m) for m in ("thread/resume", "turn/start", "turn/steer", "turn/interrupt")),
        "implicit task",
    )


async def check_side(t):
    h = t.host
    root = h.threads[0]
    path = t.thread(0)
    sides = [h.second, h.side]
    h.related = "valid"
    view = success(await t.client.get(path + "/delete-diagnostics", params=dict(epoch=t.epoch)))
    check(
        view["activeReferenceCount"] == 0
        and {r["threadId"] for r in view["items"] if r["canInclude"]} == set(sides),
        "incomplete side set",
    )

    def attempt(ids):
        return t.body(confirmId=root, savedSideChatIds=ids)

    async def delete(data):
        return await t.client.request("DELETE", path, json=data)

    for ids in ([root], sides + [h.second]):
        check((await delete(attempt(ids))).status_code == 422, "invalid side IDs")
    for ids in ([h.side], sides + [str(uuid4())]):
        check(success(await delete(attempt(ids)))["state"] == "rejected", "inexact set accepted")
    denied = attempt([])
    single = success(await delete(denied))
    bulk = batch(t, "delete", [root])
    joint = success(await t.client.post(t.base + "/batch", json=bulk))
    for row in (single, joint["items"][0]):
        check(
            row["state"] == "rejected"
            and row["deleteBlock"] == dict(reason="attached_dependency", activeReferenceCount=0),
            ("rejection reason", row["state"], row.get("deleteBlock")),
        )
    for h.related in ("foreign", "nested"):
        check(success(await delete(attempt(sides)))["state"] == "rejected", "stale side eligibility")
    check(not h.calls("thread/delete"), "unsafe delete")
    h.related = "valid"
    valid = attempt(sides)
    for _ in range(2):
        check(success(await delete(valid))["state"] == "confirmed", "side set rejected")
    check(
        h.calls("thread/delete") == [dict(threadId=root, savedSideChatIds=sides)],
        "incorrect or repeated deletion",
    )
    h.related = ""
    check(success(await t.client.get(t.record(denied))) == single, "single reason changed")
    check(
        success(await t.client.get(t.base + "/batches/" + bulk["batchId"])) == joint, "batch reason changed"
    )


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Family(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                t = Target(actor, host, db, link)
                await check_archive(t)
                await check_side(t)
                a, b = host.threads[6:8]
                host.current[b] = "busy"
                payload = batch(t, "delete", [a, b])
                route = t.base + "/batch"
                denied = await actor.post(route, json=dict(payload, confirmed=False))
                check(denied.status_code == 422, "batch deletion without confirmation")
                receipt = success(await actor.post(route, json=payload))
                x, y = receipt["items"]
                check(
                    x["state"] == "confirmed" and y["state"] == "rejected",
                    ("batch deletion", x["state"], y["state"]),
                )
                check(
                    y["deleteBlock"] == dict(reason="active_references", activeReferenceCount=1),
                    ("busy", y.get("deleteBlock")),
                )
                check(success(await actor.post(route, json=payload)) == receipt, "deletion replay")
                check(
                    host.calls("thread/delete")
                    == [
                        dict(threadId=host.threads[0], savedSideChatIds=[host.second, host.side]),
                        dict(threadId=a),
                    ],
                    "batch deletion scope",
                )
                check(not host.unexpected, host.unexpected)
    print("PASS", "Rust" if binary else "Python", "archive scope, exact side chats and delete receipts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
