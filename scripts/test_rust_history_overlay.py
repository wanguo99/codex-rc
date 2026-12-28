"""P2-07 F16-018/019. Reconcile historical and live data on an isolated stock peer."""

import asyncio
import hashlib
import json

from codex_rc.domain import TRANSCRIPT_PAGE_BYTES, budget_item, display_item
from rust_diff import check
from rust_fixture import ACTIVE, success
from test_rust_history_continuation import fetch
from test_rust_history_merge import LiveHistory, main
from test_rust_history_pages import ITEMS, TURNS, item, page, turn

BODY = '合成🙂"\n' * 7200
SECRET = "private-fixture"
ERROR = dict(message="fixture hint\nAuthorization: " + SECRET + "\ntrailing")


class Overlay(LiveHistory):
    def snapshot(self):
        row = super().snapshot()
        if self.mode == "during":
            return row | dict(status="inProgress", items=[item("answer", text="live", startedAtMs=110000)])
        if self.mode == "timing":
            return row | dict(
                items=[
                    item(
                        "prompt",
                        "userMessage",
                        content=[dict(type="text", text="live prompt")],
                        startedAtMs=2100,
                    ),
                    item("answer", text="live answer", startedAtMs=2300, completedAtMs=2400),
                    item(
                        "a",
                        "commandExecution",
                        command="live",
                        aggregatedOutput="live output",
                        startedAtMs=2500,
                    ),
                    item("b", "commandExecution", command="live", outputDeferred=True, startedAtMs=2700),
                ]
            )
        if self.mode == "bounded":
            return row | dict(items=[item("answer", text=BODY, completedAtMs=116000)])
        if self.mode == "tail":
            return row | dict(
                status="failed", items=[item("cmd", "commandExecution", command="fixture")], error=ERROR
            )
        return row

    async def rpc(self, ws, method, p):
        if self.mode == "tail" and method == TURNS and not p.get("cursor"):
            return {"data": [], "nextCursor": None}
        if self.mode == "persisted" and method == TURNS:
            return {"data": [turn("older") | dict(status="failed", error=ERROR)]}
        if method == ITEMS:
            check(ws in self.readers, "dedicated reader")
            key = p["turnId"]
            if self.mode == "during":
                self.pause.set()
                await self.gate.wait()
            if self.mode == "timing":
                if p.get("deferOutput"):
                    return page(
                        key,
                        [
                            item("answer", text="stored", startedAtMs=0, completedAtMs=4500),
                            item(
                                "prompt",
                                "userMessage",
                                content=[dict(type="text", text="stored prompt")],
                                clientId="history-echo",
                            ),
                        ],
                    )
                return page(
                    key,
                    [
                        item(
                            "b",
                            "commandExecution",
                            command="stored",
                            aggregatedOutput="stored output",
                            startedAtMs=4000,
                            completedAtMs=4800,
                        ),
                        item(
                            "a",
                            "commandExecution",
                            command="stored",
                            aggregatedOutput="stored output",
                            startedAtMs=5000,
                        ),
                    ],
                )
        return await super().rpc(ws, method, p)


async def during(w):
    h = w.host
    async with asyncio.timeout(10):
        task = asyncio.create_task(fetch(w))
        try:
            await h.pause.wait()
            await h.notify("item/agentMessage/delta", turnId="current", itemId="answer", delta=" received")
            await h.notify("model/rerouted", turnId="current", toModel="actual-at-return")
            # Observe the primary connection independently before releasing the
            # secondary reply. The same history lookup must see both changes.
            scope = dict(target=w.base.split("/")[-1], threadId=ACTIVE, epoch=w.query["epoch"])
            await w.socket.send(json.dumps(dict(type="transcript.subscribe", scope=scope, subscription=1)))
            while True:
                frame = json.loads(await w.socket.recv())
                if frame["type"] == "transcript.live" and any(
                    t.get("actualModel") == "actual-at-return" for t in frame["turns"]
                ):
                    break
            check(not task.done(), "history must still be pending")
            h.gate.set()
            (current,) = (await task)["turns"]
            (answer,) = current["items"]
            check(
                answer["text"] == "live received" and current.get("actualModel") == "actual-at-return",
                "in-flight update",
            )
            first = hashlib.blake2s(b"answer\0live", digest_size=12).hexdigest()
            latest = hashlib.blake2s(first.encode() + b"\0 received", digest_size=12).hexdigest()
            check(answer["contentVersion"] == latest, "delta version chain")
            check(len(h.calls(TURNS)) == len(h.calls(ITEMS)) == 1, "no compensating reads")
        finally:
            h.gate.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def timing(w):
    (current,) = (await fetch(w))["turns"]
    prompt, answer = current["items"]
    check(
        (prompt["text"], prompt["clientId"], prompt["startedAtMs"]) == ("live prompt", "history-echo", 2100),
        "echo fallback",
    )
    check(
        (answer["text"], answer["startedAtMs"], answer["completedAtMs"]) == ("live answer", 0, 4500),
        "stored timestamps survive",
    )
    a, b = success(await w.peer.get(w.thread() + "/turns/current/activity"))["items"]
    check((a["output"], a["startedAtMs"]) == ("live output", 5000), "live output with producer timing")
    check(
        (b["output"], b["startedAtMs"], b["completedAtMs"]) == ("stored output", 2700, 4800),
        "explicit output and deferred timing",
    )
    check(not b.get("truncatedOutput"), "deferred flag must not hide explicit output")
    check(len(w.host.calls(ITEMS)) == 2 and len(w.host.calls(TURNS)) == 1, "no redundant activity reads")


async def isolated(w):
    path = w.thread() + "/turns/current/activity"
    for archived in (False, True, False):
        (current,) = (await fetch(w, archived=archived))["turns"]
        (answer,) = current["items"]
        (cmd,) = success(await w.owner.get(path, params=dict(archived=archived)))["items"]
        if archived:
            check(
                answer["text"] == "disk-current" and not answer.get("completedAtMs"),
                "archived text isolation",
            )
            check(
                cmd.get("startedAtMs") is None and current.get("durationMs") is None,
                "archived timing isolation",
            )
        else:
            check(answer["text"] == "complete live reply" and cmd["startedAtMs"] == 110000, "live overlay")
    check(len(w.host.calls(ITEMS)) == 6 and len(w.host.calls(TURNS)) == 3, "independent namespaces")


async def bounded(w):
    source = display_item(w.host.snapshot()["items"][0])
    source.update(startedAtMs=111000, status="completed")
    expected = budget_item(source, 30)
    for actor in (w.owner, w.peer):
        response = await actor.get(w.thread() + "/transcript")
        (current,) = success(response)["turns"]
        (answer,) = current["items"]
        check(
            len(response.content) <= TRANSCRIPT_PAGE_BYTES and answer["truncatedText"],
            "bounded post-merge preview",
        )
        check(
            all(answer.get(key) == value for key, value in expected.items()), "fit once with the live version"
        )


async def tail(w):
    first = await fetch(w)
    (last,) = first["turns"]
    check(
        last["items"] == [] and last["hasActivity"] and not first.get("nextCursor"),
        "failure without native history",
    )
    check(last["failureMessage"] == "fixture hint" and SECRET not in str(first), "sanitized cached failure")
    check((await fetch(w, archived=True))["turns"] == [], "no archived tail synthesis")
    check(not w.host.calls(ITEMS), "tail requires no additional provider read")


async def persisted(w):
    first = await fetch(w)
    (row,) = first["turns"]
    check(row["status"] == "failed" and row["failureMessage"] == "fixture hint", "sanitized stored failure")
    check(SECRET not in str(first) and "trailing" not in str(first), "no diagnostic payload")


if __name__ == "__main__":
    main(__doc__, Overlay, during, timing, isolated, bounded, tail, persisted)
