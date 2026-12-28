"""P2-02. Compare isolated workbench feeds, device recovery and process shutdown over WSS."""

import asyncio
from contextlib import AsyncExitStack
import json
import secrets
import shutil
from uuid import uuid4

from rust_diff import check, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, TURN, approval, eventually, login, success
from test_rust_accounts import USERS, rotate
from test_rust_intent import IntentHost
from test_rust_notice import restarted, shutdown, stage
from test_rust_workspace_frames import count, expect_close, first, main, message, ping, pong, profile, stream

BURST = 32


def version(targets, scope):
    check(list(targets) == [scope["target"]], "only the authorized online target")
    row = targets[scope["target"]]
    check(set(row) == {"epoch", "revision", "catalogRevision", "preferencesRevision"}, "versions only")
    check(row["epoch"] == scope["epoch"], "current epoch")
    check(all(type(row[key]) is int and row[key] >= 0 for key in row if key != "epoch"), "revision fields")
    return row["revision"]


async def changed(ws, scope, floor):
    frames = 0
    async with asyncio.timeout(6):
        while True:
            frames += 1
            targets = await first(ws)
            if floor is None and not targets:
                return frames
            current = version(targets, scope)
            if floor is not None and current >= floor:
                return frames


async def select(ws, scope, text):
    await ws.send(message(dict(type="transcript.subscribe", subscription=1, scope=scope)))
    async with asyncio.timeout(6):
        while True:
            frame = json.loads(await ws.recv())
            if frame["type"] == "targets.changed":
                version(frame["targets"], scope)
                continue
            check(frame["type"] == "transcript.live" and frame["schemaVersion"] == 2, "selected stream")
            check(frame["subscription"] == 1 and frame["reset"], "fresh subscription snapshot")
            check(frame["threadId"] == ACTIVE and frame["targetId"] == scope["target"], "selected thread")
            check(frame["epoch"] == scope["epoch"], "selected epoch")
            check(frame["turns"][0]["items"][0]["text"] == text, "current bounded reply")
            return


async def attach(host, actor):
    host.loaded.clear()
    host.pending = None
    target = success(await actor.post(ENROLL, json=host.enrollment(False)))
    base = "targets/" + target["targetId"]
    body = {"operationId": str(uuid4()), "connectionEpoch": target["connectionEpoch"]}
    path = base + "/threads/" + ACTIVE
    check(success(await actor.post(path + "/resume", json=body))["state"] == "confirmed", "resume")

    async def attached():
        active = success(await actor.get(base + "/active-threads"))["threads"]
        return any(t["id"] == ACTIVE and t["attached"] for t in active)

    await eventually(attached)
    return base, dict(target=target["targetId"], epoch=target["connectionEpoch"], threadId=ACTIVE)


async def pending(actor, base, expected):
    async def revision():
        view = success(await actor.get(base + "/pending"))
        items = [(i["threadId"], i["pendingCount"]) for i in view["items"] if i["pendingCount"]]
        return view["revision"] if items == [(thread, 1) for thread in expected] else None

    return await eventually(revision)


async def feed(root, binary, dist, port):
    async with (
        IntentHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, _),
        login(url, state, password) as peer,
    ):
        temporary = secrets.token_urlsafe(24)
        success(await owner.post(USERS, json={"username": "outsider", "password": temporary}))
        base, scope = await attach(host, owner)
        async with login(url, state, temporary, "outsider") as outsider:
            await rotate(outsider, temporary, secrets.token_urlsafe(24))
            async with stream(peer, state) as fast, stream(outsider, state) as outside:
                initial = version(await first(fast), scope)
                check(not await first(outside), "foreign map empty")
                async with stream(owner, state) as slow:
                    version(await first(slow), scope)
                    await count(owner, 2)
                    await select(slow, scope, "Fixture reply")
                    # Pause this reader only. This checks observable isolation,
                    # not a deterministic kernel send-buffer timeout.
                    slow.transport.pause_reading()
                    try:
                        for i in range(BURST):
                            await host.emit(
                                "thread/settings/updated",
                                threadSettings={"model": "synthetic", "effort": "low" if i % 2 else "high"},
                            )
                            await host.emit(
                                "item/agentMessage/delta", turnId=TURN, itemId="answer", delta="x" * 8
                            )
                        host.pending = approval()
                        await host.broadcast(host.pending)
                        approval_revision = await pending(peer, base, [ACTIVE])
                        check(approval_revision > initial, "approval advances revision")
                        wakes = await changed(fast, scope, approval_revision)
                        check(wakes < BURST, "coalesced metadata without transcript")
                        await outside.send(ping(1))
                        await pong(outside, 1)
                    finally:
                        # Simulate loss without a close handshake. Buffered data
                        # on this socket cannot be reused as a new selection.
                        slow.transport.abort()
                await count(peer, 1)
                async with stream(owner, state) as fresh:
                    check(version(await first(fresh), scope) >= approval_revision, "fresh owner versions")
                    await select(fresh, scope, "Fixture reply" + "x" * 8 * BURST)
                    check(await pending(owner, base, [ACTIVE]) == approval_revision, "approval still pending")
                    await fresh.send(message(dict(type="transcript.subscribe", subscription=2, scope=None)))
                    await fresh.send(ping(2))
                    await pong(fresh, 2)
                    await host.resolve()
                    resolved = await pending(owner, base, [])
                    check(resolved > approval_revision, "terminal resolution")
                    await asyncio.gather(*(changed(ws, scope, resolved) for ws in (fast, fresh)))
                    check(len(host.calls("thread/resume")) == 1 and not host.responses, "no replay or reply")
                    check(not host.calls("turn/start") and not host.unexpected, "observation only")
                    success(await owner.post(base + "/disconnect", json={"connectionEpoch": scope["epoch"]}))
                    await asyncio.gather(*(changed(ws, scope, None) for ws in (fast, fresh)))
                    await outside.send(ping(2))
                    await pong(outside, 2)
            await count(outsider, 0)
        await count(owner, 0)
        async with stream(owner, state) as rebuilt:
            check(not await first(rebuilt), "offline target removed after last listener exits")


async def lifecycle(root, binary, dist, port):
    # Only stage the disposable copy. No live update command is run.
    rust = binary is not None
    program = root / "codex-rc"
    if rust:
        shutil.copyfile(binary, program)
        program.chmod(0o700)
    else:
        program.touch(mode=0o600)
    url = f"https://127.0.0.1:{port}"
    password, marker = secrets.token_urlsafe(24), secrets.token_hex(16)
    async with AsyncExitStack() as stack:
        service = start_rust(root, port, program) if rust else start_python(root, port, dist)
        with service as (initial, cert, _):
            state = cert.parent
            owner = await stack.enter_async_context(login(url, state, initial))
            await rotate(owner, initial, password)
            peer = await stack.enter_async_context(login(url, state, password))
            private = [marker, initial, password]
            for client in (owner, peer):
                private.extend(client.cookies.values())
                private.append(client.headers["X-RC-Device"])
        for case in ("prepared", "ordinary"):
            stage(program, "ordinary", marker)
            async with (
                restarted(root, program, state, port, dist, rust) as proc,
                stream(owner, state) as first_page,
                stream(peer, state) as second_page,
            ):
                sockets = first_page, second_page
                for ws in sockets:
                    check(not await first(ws), "fresh map before heartbeat")
                    await ws.send(ping(1))
                    await pong(ws, 1)
                if case == "prepared":
                    stage(program, case, marker)
                    await shutdown(proc, rust, sockets, [True, True], case, private)
                else:
                    if rust:
                        proc.terminate()
                    else:
                        proc.stdin.close()
                    async with asyncio.timeout(3):
                        await asyncio.gather(*(expect_close(ws, 1012, case) for ws in sockets))
                        output, error = await proc.communicate()
                    check(proc.returncode == 0, "ordinary restart")
                    check(not any(v.encode() in output + error for v in private), "private process log")


if __name__ == "__main__":
    main(__doc__, dict(feed=feed, lifecycle=lifecycle))
