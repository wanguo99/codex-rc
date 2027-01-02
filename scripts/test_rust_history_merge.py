"""P2-07 F16. Overlay a verified live turn onto older native H108 reads."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing
from hashlib import blake2s
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from types import SimpleNamespace

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, login, success, workbench
from test_rust_accounts import rotate
from test_rust_history_continuation import Continuation, fetch
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_live_scope import Stream, latest
from test_rust_reading_position import Workspace


class LiveHistory(Continuation):
    def __init__(self, root, mode):
        super().__init__(root, mode)
        self.loaded.add(ACTIVE)
        self.latest = "current"
        self.running = mode in {"streaming", "interleaved"}
        self.waiting = asyncio.Event()
        self.release_items = asyncio.Event()

    def snapshot(self):
        live = turn("current") | dict(
            itemsView="full",
            startedAt=110,
            items=[
                item("answer", text="complete live reply", completedAtMs=116000),
                item("cmd", "commandExecution", command="fixture", outputDeferred=True, startedAtMs=110000),
            ],
        )
        if self.mode == "failed":
            return live | dict(
                status="failed", items=live["items"][1:], error=dict(message="fixture failure")
            )
        if self.running:
            return live | dict(status="inProgress", items=[item("answer", text="live", startedAtMs=110000)])
        return live | dict(completedAt=118, durationMs=7701)

    async def notify(self, method, **params):
        # Notifications belong to the primary channel, never the history reader.
        await self.primary.send(json.dumps(dict(method=method, params=dict(threadId=ACTIVE, **params))))

    async def rpc(self, ws, method, p):
        if method == "thread/resume":
            check(p["threadId"] == ACTIVE, "unrelated attach")
            return {"thread": self.meta(ACTIVE), "initialTurnsPage": {"data": [self.snapshot()]}}
        if method == TURNS:
            return (
                {"data": [turn("prior")]}
                if p.get("cursor")
                else {"data": [turn(self.latest)], "nextCursor": "prior"}
            )
        if method == ITEMS:
            check(ws in self.readers, "unscoped item read")
            key = p["turnId"]
            if self.mode == "interleaved" and key == "current" and p.get("deferOutput"):
                self.waiting.set()
                await asyncio.wait_for(self.release_items.wait(), 8)
            if key == "current" and not p.get("deferOutput"):
                return page(
                    key, [item("cmd", "commandExecution", command="fixture", aggregatedOutput="retained")]
                )
            return page(key, [item("answer", text="disk-" + key, startedAtMs=111000)])
        return await super().rpc(ws, method, p)


async def merged(w):
    first = await fetch(w)
    (row,) = first["turns"]
    check(row["id"] == "current" and first["prefetchOlder"] and first["nextCursor"], "complete turn hint")
    check((row["startedAt"], row["completedAt"], row["durationMs"]) == (110, 118, 7701), "native duration")
    (a,) = row["items"]
    check(
        (a["text"], a["startedAtMs"], a["completedAtMs"]) == ("complete live reply", 111000, 116000),
        "mixed times",
    )
    check(row["hasActivity"] and row["cachedActivityCount"] == 1, "deferred activity")
    activity = success(await w.peer.get(w.thread() + "/turns/current/activity"))
    (cmd,) = activity["items"]
    check(
        cmd["output"] == "retained" and not cmd.get("truncatedOutput") and cmd["startedAtMs"] == 110000,
        "explicit command",
    )
    previous = await fetch(w, cursor=first["nextCursor"])
    (prior,) = previous["turns"]
    (old,) = prior["items"]
    check(
        prior["id"] == "prior" and old["text"] == "disk-prior" and not old.get("completedAtMs"),
        "identity includes turn",
    )
    check(not previous.get("prefetchOlder") and not previous["nextCursor"], "no repeated hint")


async def streaming(w):
    await w.host.notify("item/agentMessage/delta", turnId="current", itemId="answer", delta="-suffix")
    await w.host.notify("model/rerouted", turnId="current", toModel="actual-test")
    async with asyncio.timeout(6):
        while True:
            (current,) = (await fetch(w))["turns"]
            if current.get("actualModel") == "actual-test":
                break
            await asyncio.sleep(0.05)
    check(
        current["status"] == "inProgress" and current["startedAt"] == 110 and not current.get("durationMs"),
        "active status",
    )
    check(current["items"][0]["text"] == "live-suffix", "streamed text survives older page")


async def interleaved(w):
    """Streaming must remain live when both devices await a stale stored page."""
    host = w.host
    reader = Stream(w.socket, SimpleNamespace(base=w.base, epoch=w.query["epoch"]))
    check((await reader.read())["type"] == "targets.changed", "authenticated feed")
    view = await reader.select()
    check(latest(view)["text"] == "live", "attached reply missing")
    path = w.thread() + "/transcript"
    body = "live"

    def version(previous, text):
        return blake2s((previous + "\0" + text).encode(), digest_size=12).hexdigest()

    current = version("answer", body)
    async with asyncio.TaskGroup() as group:
        waiters = [group.create_task(device.get(path)) for device in (w.owner, w.peer)]
        try:
            await asyncio.wait_for(host.waiting.wait(), 5)
            for text in ("汉", "\n🙂"):
                await host.notify("item/agentMessage/delta", turnId="current", itemId="answer", delta=text)
                changed = latest(await reader.live())
                check(changed.get("delta") == text and "text" not in changed, "suffix while page blocked")
                body += text
                current = version(current, text)
            check(all(not job.done() for job in waiters), "storage gate did not hold both readers")
        finally:
            host.release_items.set()
    for job in waiters:
        (row,) = success(job.result())["turns"]
        (answer,) = row["items"]
        check(
            answer.get("contentVersion") == current and answer["text"] == body,
            "stale storage won or streaming version was recomputed from rendered text",
        )
    check(latest(await reader.select())["text"] == body, "stored response rolled back live projection")
    await reader.quiet()


async def failed(w):
    w.host.latest = "previous"
    first = await fetch(w)
    check([r["id"] for r in first["turns"]] == ["previous", "current"], "failed tail appended")
    tail = first["turns"][-1]
    check(
        tail["items"] == []
        and tail["failureMessage"] == "fixture failure"
        and tail["status"] == "failed"
        and tail["hasActivity"],
        "empty failure",
    )
    prior = await fetch(w, cursor=first["nextCursor"])
    check([r["id"] for r in prior["turns"]] == ["prior"], "no appended failure on continuation")
    w.host.latest = "current"
    (visible,) = (await fetch(w))["turns"]
    check(
        visible["id"] == "current" and visible["failureMessage"] == "fixture failure",
        "no duplicate failure on overlap",
    )


async def short_turns(w):
    for number in range(45):
        key = f'短轮-"{number}'
        await w.host.notify(
            "turn/completed", turn=dict(id=key, status="completed", items=[item("answer", text="短回复")])
        )
    w.host.latest = key
    async with asyncio.timeout(6):
        while (await fetch(w))["turns"][0]["items"][0]["text"] != "短回复":
            await asyncio.sleep(0.05)
    w.host.latest = "current"
    (row,) = (await fetch(w))["turns"]
    check(row["items"][0]["text"] == "complete live reply", "no fixed 24-turn eviction")


async def exercise(root, binary, dist, case, fixture, scenario):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        host = fixture(root, case)
        await stack.enter_async_context(host.listen())
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        initial, cert, database = stack.enter_context(service)
        owner = await stack.enter_async_context(login(url, cert.parent, initial))
        password = secrets.token_urlsafe(24)
        await rotate(owner, initial, password)
        peer = await stack.enter_async_context(login(url, cert.parent, password))
        base = "targets/" + success(await owner.post(ENROLL, json=host.enrollment(False)))["targetId"]
        prefs = success(await owner.get(base + "/preferences"))
        w = Workspace(
            host, owner, peer, None, base, dict(epoch=prefs["epoch"], scope=prefs["scope"]), database
        )
        w.socket = await stack.enter_async_context(
            workbench(peer, url, cert.parent, peer.headers["X-RC-Device"])
        )
        async with asyncio.timeout(10):
            while (
                not host.calls("thread/resume")
                or not success(await peer.get(w.thread() + "/control"))["thread"]["attached"]
            ):
                await asyncio.sleep(0.04)
        await scenario(w)
        check(
            len(host.calls("thread/resume")) == 1 and not host.responses and not host.unexpected,
            "no reattach or response",
        )
        check(
            not any(host.calls(m) for m in ("thread/start", "turn/start", "turn/steer", "turn/interrupt")),
            "native writes",
        )
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            check(not db.execute("SELECT 1 FROM central_operations").fetchone(), "journal writes")
    print("PASS", "Rust" if binary else "Python", case, flush=True)


def main(description, fixture, *scenarios):
    cases = {s.__name__: s for s in scenarios}
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--python-only", action="store_true")
    mode.add_argument("--candidate-only", action="store_true")
    parser.add_argument("--case", choices=cases, action="append")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        for case in args.case or cases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(
                    exercise(Path(tmp), binary, args.dist.resolve(strict=True), case, fixture, cases[case])
                )
    finish()


if __name__ == "__main__":
    main(__doc__, LiveHistory, merged, streaming, interleaved, failed, short_turns)
