"""P2-04. Isolate subscription cancellation, target switching and selected history reads."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, closing
from functools import partial
import json
from pathlib import Path
import sqlite3

from rust_diff import ROOT, check
from rust_fixture import ENROLL, TURN, eventually, login, success
from test_rust_admission import Host
from test_rust_device_switch import device, expire
from test_rust_intent import IntentHost
from test_rust_workspace_events import attach
from test_rust_workspace_frames import count, expect_close, first, main, message, ping, profile, stream


@asynccontextmanager
async def paused_discovery(host, thread):
    host.pause = "thread/read"
    host.loaded.add(thread)
    await host.broadcast(dict(method="thread/started", params=dict(thread=host.meta(thread))))
    async with asyncio.timeout(8):
        while not host.held:
            await asyncio.sleep(0.01)
    check(not host.calls("thread/resume"), "discovery pending before attachment")
    try:
        yield
    finally:
        host.pause = None
        for transport, result in host.held:
            await transport.send(result)


async def cancellation(root, binary, dist, port):
    # Leave a valid login but expire the only subscribed one between native
    # discovery and attachment. The SSH transport and account remain healthy.
    async with (
        Host(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, database),
        login(url, state, password) as peer,
    ):
        link = success(await owner.post(ENROLL, json=host.enrollment(False)))
        target = link["targetId"]
        thread = host.threads[0]
        async with stream(owner, state) as ws:
            check(target in await first(ws), "online target")
            async with paused_discovery(host, thread):
                with closing(sqlite3.connect(database)) as db:
                    expire(db, owner)
            await expect_close(ws, 1008, "last valid workbench expired")
        await count(peer, 0)
        check(not host.calls("thread/resume"), "no attachment for expired watcher")
        async with stream(peer, state) as replacement:
            check(
                (await first(replacement))[target]["epoch"] == link["connectionEpoch"], "same online target"
            )

            async def attached():
                return bool(host.calls("thread/resume"))

            await eventually(attached, 7)
            check([p["threadId"] for p in host.calls("thread/resume")] == [thread], "fresh subscription")
        check(not host.unexpected and not host.responses, "no synthetic writes")


async def peer_subscription(root, binary, dist, port, *, cancel, overlap=False):
    # A keeps its login but B is the only subscriber when discovery starts.
    async with (
        Host(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, database),
        login(url, state, password) as peer,
    ):
        check(device(owner) != device(peer), "distinct devices")
        link = success(await owner.post(ENROLL, json=host.enrollment(False)))
        target, epoch = link["targetId"], link["connectionEpoch"]
        check(link["state"] == "online" and epoch, "owner connection online")
        thread = host.threads[0]
        if binary is not None:
            # Rust also scans on enrollment. Let it capture the empty loaded list.
            async with asyncio.timeout(8):
                while not host.calls("thread/loaded/list"):
                    await asyncio.sleep(0.01)

        async def attached(client):
            async def published():
                if not host.calls("thread/resume"):
                    return False
                page = success(await client.get(f"targets/{target}/active-threads"))
                check(page["targetId"] == target and page["epoch"] == epoch, "same active projection")
                return any(row["id"] == thread and row["attached"] for row in page["threads"])

            await eventually(published, 7)

        async with AsyncExitStack() as pages:

            async def join_owner():
                replacement = await pages.enter_async_context(stream(owner, state))
                check((await first(replacement))[target]["epoch"] == epoch, "owner on original connection")

            async with stream(peer, state) as ws:
                check((await first(ws))[target]["epoch"] == epoch, "peer on original connection")
                await count(owner, 1)
                async with paused_discovery(host, thread):
                    if overlap:
                        await join_owner()
                        await count(owner, 2)
                        # Joining the same feed wakes B while both logins
                        # are still valid. Finish that exchange before expiry.
                        await barrier(ws, 17)
                    if cancel:
                        with closing(sqlite3.connect(database)) as db:
                            expire(db, peer)
                        retired_at = len(host.frames)
                if cancel:
                    await expect_close(ws, 1008, "subscribed peer expired")
                else:
                    await attached(peer)
                    await count(owner, 1)
            if cancel:
                if not overlap:
                    await count(owner, 0)
                    check(not host.calls("thread/resume"), "idle owner login cannot authorize attachment")
                    await join_owner()
                await count(owner, 1)
                await attached(owner)
        await count(owner, 0)
        check([p["threadId"] for p in host.calls("thread/resume")] == [thread], "one attachment")
        if binary is not None and cancel:
            # Rust pins the scan to B's page. Even an overlapping A must
            # rediscover this thread before it can authorize attachment.
            after = host.frames[retired_at:]
            resume = next(i for i, frame in enumerate(after) if frame.get("method") == "thread/resume")
            check(
                any(
                    frame.get("method") == "thread/read"
                    and frame.get("params", {}).get("threadId") == thread
                    and frame["params"].get("includeTurns") is False
                    for frame in after[:resume]
                ),
                "replacement page rediscovered the thread",
            )
        check(not host.unexpected and not host.responses and not host.calls("turn/start"), "no native writes")


async def receive(ws):
    async with asyncio.timeout(5):
        while True:
            frame = json.loads(await ws.recv())
            check(frame["schemaVersion"] == 2, "event version")
            if frame["type"] != "targets.changed":
                return frame


async def subscribe(ws, n, scope):
    await ws.send(message(dict(type="transcript.subscribe", subscription=n, scope=scope)))


async def patch(ws, n, scope, text, *, reset=True):
    frame = await receive(ws)
    check(frame["type"] == "transcript.live" and frame["subscription"] == n, "single selection")
    check(
        frame["targetId"] == scope["target"]
        and frame["epoch"] == scope["epoch"]
        and frame["threadId"] == scope["threadId"],
        "bound scope",
    )
    check(frame["reset"] == reset, "selection baseline")
    if text is None:
        check(frame["turns"] == [], "isolated empty snapshot")
    else:
        check(frame["turns"][0]["items"][0]["text" if reset else "delta"] == text, "selected text")


async def barrier(ws, n):
    await ws.send(ping(n))
    check(await receive(ws) == dict(type="workbench.pong", schemaVersion=2, sequence=n), "no stale content")


async def delta(host, text):
    await host.emit("item/agentMessage/delta", turnId=TURN, itemId="answer", delta=text)


async def switching(root, binary, dist, port):
    async with IntentHost(root / "one").listen() as one, IntentHost(root / "two").listen() as two:
        pins = b"".join((host.root / "known_hosts").read_bytes() for host in (one, two))
        (root / "known_hosts").write_bytes(pins)
        async with profile(root, binary, dist, port) as (owner, _, _, state, _):
            _, a = await attach(one, owner)
            _, b = await attach(two, owner)
            check(a["target"] != b["target"] and a["threadId"] == b["threadId"], "same native id")
            async with stream(owner, state) as ws:
                check(set(await first(ws)) == {a["target"], b["target"]}, "two targets")
                await subscribe(ws, 1, a)
                await patch(ws, 1, a, "Fixture reply")
                await delta(one, " one")
                await patch(ws, 1, a, " one", reset=False)
                await subscribe(ws, 2, b)
                await patch(ws, 2, b, "Fixture reply")
                # Delayed old requests and same-number substitutions are inert.
                await subscribe(ws, 1, a)
                await subscribe(ws, 2, a)
                await barrier(ws, 11)
                await delta(one, " hidden")
                await delta(two, " two")
                await patch(ws, 2, b, " two", reset=False)
                await subscribe(ws, 3, None)
                await barrier(ws, 12)
                await subscribe(ws, 2, a)
                await delta(two, " detached")
                await delta(one, " later")
                await asyncio.sleep(0.35)
                await barrier(ws, 13)
                wrong = dict(a, epoch=b["epoch"])
                await subscribe(ws, 4, wrong)
                await patch(ws, 4, wrong, None)
                await subscribe(ws, 5, b)
                await patch(ws, 5, b, "Fixture reply two detached")
                await subscribe(ws, 6, a)
                await patch(ws, 6, a, "Fixture reply one hidden later")
                await barrier(ws, 14)
            for host in (one, two):
                check(len(host.calls("thread/resume")) == 1 and not host.responses, "read-only selection")
                check(not host.calls("turn/start") and not host.unexpected, "no native dispatch")


async def history(root, binary, dist, port):
    async with (
        IntentHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, _),
    ):
        _, scope = await attach(host, owner)
        frontend = ROOT / "frontend"
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_workspace_history.mjs").resolve()),
            cwd=frontend if (frontend / "node_modules").is_dir() else dist.parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            result, _ = await asyncio.wait_for(
                proc.communicate(message(dict(url=url, password=password, scope=scope)).encode()), 110
            )
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        check(proc.returncode == 0, ("Chromium", result.decode().strip()))
        await count(owner, 0)
        check(
            len(host.calls("thread/resume")) == 1 and not host.responses and not host.calls("turn/start"),
            "no replay",
        )


if __name__ == "__main__":
    main(
        __doc__,
        dict(
            cancellation=cancellation,
            switching=switching,
            history=history,
            peer_cancellation=partial(peer_subscription, cancel=True),
            peer_attachment=partial(peer_subscription, cancel=False),
            peer_overlap=partial(peer_subscription, cancel=True, overlap=True),
        ),
    )
