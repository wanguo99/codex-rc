"""P5-09 F21-093/139. Two stock Chromium workbenches and an unrelated WSS observer."""

import asyncio
import hashlib
import json
from pathlib import Path

import httpx

from codex_rc.server.appearance import DEFAULT_MENU_ORDER
from rust_contract import validate
from rust_diff import check, db_snapshot
from rust_fixture import ENROLL, eventually, login, success
from test_rust_admission import Target
from test_rust_appearance_browser import LoadedHost
from test_rust_chat_controls import READS
from test_rust_plan_browser import TURN
from test_rust_roles import create
from test_rust_workspace_frames import first, main, profile, stream
from test_rust_workspace_presence import barrier


async def prepare(host, owner):
    link = success(await owner.post(ENROLL, json=host.enrollment(remember=False)))
    target = Target(owner, host, None, link)
    check(success(await target.resume(0, target.body()))["state"] == "confirmed", "fixture attachment")
    thread = host.threads[0]
    # Ties in the prior plan distinguish unfinished-first from both chronological orders.
    previous = [
        dict(step="prior one", status="completed"),
        dict(step="prior two", status="pending"),
        dict(step="prior three", status="pending"),
        dict(step="prior four", status="completed"),
    ]
    current = [
        dict(step="one", status="completed"),
        dict(step="two", status="inProgress"),
        dict(step="three", status="pending"),
    ]
    await host.emit("turn/plan/updated", threadId=thread, turnId=TURN, plan=previous)
    await host.emit("turn/completed", threadId=thread, turn=dict(id=TURN, status="completed", items=[]))
    item = dict(id="witness", type="agentMessage", text="Live marker")
    await host.emit(
        "turn/started", threadId=thread, turn=dict(id="active", status="inProgress", items=[item])
    )
    await host.emit("turn/plan/updated", threadId=thread, turnId="active", plan=current)

    async def ready():
        view = success(await owner.get(target.thread(0) + "/details?section=plan"))
        return view["plan"] == dict(turnId="active", steps=current) and view["lastPlan"] == dict(
            turnId=TURN, steps=previous
        )

    await eventually(ready)
    return dict(target=target.id, epoch=target.epoch, threadId=thread)


async def browsers(dist, url, password, scope, host, owner, outside):
    digest = hashlib.sha256((dist / "index.html").read_bytes()).hexdigest()
    params = dict(url=url, password=password, scope=scope, digest=digest, order=DEFAULT_MENU_ORDER)
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_menu_sync.mjs").resolve()),
        cwd=dist.parent,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(90):
            proc.stdin.write(json.dumps(params).encode() + b"\n")
            await proc.stdin.drain()
            for revision in range(1, 6):
                line = await proc.stdout.readline()
                check(line, ("missing browser revision", revision))
                saved, reread = json.loads(line)
                for method, view in (("PUT", saved), ("GET", reread)):
                    request = httpx.Request(method, url + "/api/v2/appearance")
                    validate(httpx.Response(200, json=view, request=request))
                check(saved["revision"] == revision and saved == reread, "browser readback")
                check(success(await owner.get("appearance")) == saved, "independent snapshot")
                # Drain the observer after every commit, while both workbenches are still open.
                await barrier(outside)
                if revision in (2, 5):
                    await host.emit(
                        "item/agentMessage/delta",
                        threadId=scope["threadId"],
                        turnId="active",
                        itemId="witness",
                        delta=f" revision-{revision}",
                    )
                proc.stdin.write(b"ok\n")
                await proc.stdin.drain()
            proc.stdin.close()
            check(await proc.wait() == 0, "Chromium menu and plan synchronization")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def sync(root, binary, dist, port):
    check(port not in (7002, 8001), "reserved port")
    async with (
        LoadedHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, central),
    ):
        check(host.port not in (7002, 8001), "reserved SSH port")
        scope = await prepare(host, owner)
        _, secret = await create(owner, url, state, "menu-observer")
        before = db_snapshot(central)["operations"]
        offset = len(host.frames)
        async with login(url, state, secret, "menu-observer") as other, stream(other, state) as outside:
            check(await first(outside) == {}, "observer has no targets")
            await browsers(dist, url, password, scope, host, owner, outside)
            await barrier(outside)
            check(success(await other.get("appearance")) == dict(revision=0, settings=None), "other user")
        check(db_snapshot(central)["operations"] == before, "unexpected management operation")
        methods = {frame.get("method") for frame in host.frames[offset:]}
        check(methods <= READS, ("unexpected native RPC", methods - READS))
        check(len(host.calls("thread/resume")) == 1 and not host.unexpected, "only setup attached")
        check(host.loaded == {scope["threadId"]} and len(host.auth) == 1, "same thread and SSH session")
        print("PASS two Chromium devices, 5 synced revisions, 2 live deltas, unrelated WSS quiet")


if __name__ == "__main__":
    main(__doc__, dict(sync=sync))
