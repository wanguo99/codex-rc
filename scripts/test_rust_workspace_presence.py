"""P2-03. Check visibility reports and revision-only appearance changes in isolated workbenches."""

import asyncio
import json
from pathlib import Path
import secrets

from codex_rc.events import MutesChanged
from codex_rc.server.appearance import AppearanceView, DEFAULT_MENU_ORDER, LAYOUT_FIELDS, PersonalSettings
from rust_diff import ROOT, check
from rust_fixture import ACTIVE, TURN, login, success
from test_rust_accounts import USERS, rotate
from test_rust_intent import IntentHost
from test_rust_scopes import appearance
from test_rust_workspace_events import attach, select, version
from test_rust_workspace_frames import count, first, main, message, ping, pong, profile, stream


async def next_frame(ws):
    async with asyncio.timeout(4):
        while True:
            frame = json.loads(await ws.recv())
            if frame["type"] != "targets.changed":
                return frame
            check(frame["schemaVersion"] == 2 and len(frame["targets"]) == 1, "active versions only")


async def barrier(*sockets):
    # Python handles probes before invalidations. Two pongs force an entire
    # pass after the preceding save without relying on an arbitrary sleep.
    for sequence in (1, 2):
        for ws in sockets:
            await ws.send(ping(sequence))
            check(
                await next_frame(ws) == dict(type="workbench.pong", schemaVersion=2, sequence=sequence),
                "no unexpected invalidation",
            )


async def notice(ws, revision):
    frame = await next_frame(ws)
    expected = MutesChanged(type="mutes.changed", schemaVersion=2, revision=revision)
    check(frame == expected.model_dump(), ("only owner revision", revision))


async def report(ws, visible):
    await ws.send(message(dict(type="workbench.visibility", visible=visible)))
    await barrier(ws)


async def visibility(root, binary, dist, port):
    # There is intentionally no HTTP endpoint exposing the notification
    # service's foreground lease. Exercise the observable wire behavior here.
    async with (
        IntentHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, _),
        login(url, state, password) as peer,
    ):
        _, scope = await attach(host, owner)
        async with stream(owner, state) as active, stream(peer, state) as second:
            for ws in (active, second):
                version(await first(ws), scope)
            await select(active, scope, "Fixture reply")
            async with stream(owner, state) as background:
                version(await first(background), scope)
                await count(owner, 3)
                await report(active, True)
                await report(background, True)
                await report(second, False)
                await report(active, True)
                await report(background, False)
                await report(background, True)
            await count(peer, 2)
            await report(active, False)
            await report(second, True)
            await report(active, True)
            await host.emit("item/agentMessage/delta", turnId=TURN, itemId="answer", delta=" active")
            frame = await next_frame(active)
            check(frame["type"] == "transcript.live" and not frame["reset"], "subscription retained")
            check(frame["turns"][0]["items"][0]["delta"] == " active", "same text baseline")
            await barrier(second)
        await count(owner, 0)
        check(len(host.calls("thread/resume")) == 1 and not host.responses, "read-only lifetime")


async def updates(owner, peer, state, outside, scope, layout):
    def readback(saved):
        # Check all wire fields in the detailed layout cases. For legacy
        # requests use the agreed defaults for omitted layout fields.
        return saved if layout else AppearanceView.model_validate(saved).model_dump()

    async with stream(owner, state) as first_page, stream(peer, state) as second_page:
        pages = first_page, second_page
        for ws in pages:
            version(await first(ws), scope)
        await select(first_page, scope, "Fixture reply")
        view = success(await peer.get("appearance"))
        check(view == {"revision": 0, "settings": None}, "fresh appearance")

        async def save(notify, **fields):
            nonlocal view
            revision = view["revision"]
            client, reader = (owner, peer) if revision % 2 == 0 else (peer, owner)
            body = appearance(revision, "dark")
            body["settings"].update(fields)
            expected = PersonalSettings.model_validate(body["settings"]).model_dump()
            expected["popupExceptions"] = []
            if view["settings"]:
                for field in LAYOUT_FIELDS | {"mutedSessions"}:
                    if field not in fields:
                        expected[field] = view["settings"][field]
            saved = success(await client.put("appearance", json=body))
            view = dict(revision=revision + 1, settings=expected)
            check(readback(saved) == view, ("defaults and omitted fields", revision))
            check(readback(success(await reader.get("appearance"))) == view, "second device readback")
            if notify:
                await asyncio.gather(*(notice(ws, revision + 1) for ws in pages))
            await barrier(*pages)

        async def rejected(revision, status, **fields):
            body = appearance(revision, "light")
            body["settings"].update(fields)
            response = await peer.put("appearance", json=body)
            check(response.status_code == status, ("invalid appearance", status, response.status_code))
            check(readback(success(await owner.get("appearance"))) == view, "rejected change did not commit")
            await barrier(*pages)

        if layout:
            order = list(DEFAULT_MENU_ORDER)
            await save(False, sessionMenuOrder=order)
            await save(True, sessionMenuActions=["goal", "plan"])
            await rejected(1, 409, sessionMenuActions=[])
            await save(False, sessionMenuActions=["goal", "plan"])
            await save(True, sessionMenuOrder=order[::-1])
            await save(True, sessionMenuActions=[])
            await save(True, planStageOrder="forward")
            await save(True, planStageOrder="unfinished")
            await save(True, chatSwipeLeft="menu")
            await save(True, chatButtons=[])
            await save(True, chatButtons=["terminal", "plan"])
            await save(True, chatButtons=["plan", "terminal"])
            await save(False, theme="light")
            for invalid in (
                {"chatButtons": ["plan", "plan"]},
                {"sessionMenuActions": ["pin", "pin"]},
                {"sessionMenuOrder": order[:-1]},
                {"sessionMenuOrder": order[:-1] + order[:1]},
                {"chatSwipeLeft": "hidden"},
                {"planStageOrder": "none"},
            ):
                await rejected(view["revision"], 422, **invalid)

        a = dict(target=scope["target"], threadId=ACTIVE)
        b = dict(target="offline", threadId="界" * 512 if layout else "alternate")
        if layout:
            await save(True, mutedSessions=[a, b], chatButtons=[])
        else:
            await save(True, mutedSessions=[a, b])
            await rejected(0, 409, mutedSessions=[])
            await save(False, theme="light", mutedSessions=[a, b])
        latest = view["revision"] if layout else 1
        await save(False, mutedSessions=[b, a])
        await save(False, popupExceptions=[a])
        # A new page joining a live feed receives the last relevant revision,
        # not a replay of every settings write.
        async with stream(owner, state) as joined:
            version(await first(joined), scope)
            await notice(joined, latest)
            await barrier(joined)
        await save(True, mutedSessions=[])
        await outside.send(ping(1))
        await pong(outside, 1)


async def layouts(root, binary, dist, port):
    await mutes(root, binary, dist, port, layout=True)


async def mutes(root, binary, dist, port, *, layout=False):
    async with (
        IntentHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, _),
        login(url, state, password) as peer,
    ):
        temporary = secrets.token_urlsafe(24)
        success(await owner.post(USERS, json={"username": "outsider", "password": temporary}))
        _, scope = await attach(host, owner)
        async with login(url, state, temporary, "outsider") as other:
            await rotate(other, temporary, secrets.token_urlsafe(24))
            async with stream(other, state) as outside:
                check(not await first(outside), "foreign map empty")
                await updates(owner, peer, state, outside, scope, layout)
                check(success(await other.get("appearance"))["settings"] is None, "foreign settings empty")
                await count(owner, 0)
                async with stream(peer, state) as fresh:
                    version(await first(fresh), scope)
                    await barrier(fresh)
                check(len(host.calls("thread/resume")) == 1 and not host.responses, "layout kept selection")


async def browser(root, binary, dist, port):
    async with profile(root, binary, dist, port) as (owner, password, url, _, _):
        frontend = ROOT / "frontend"
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_presence_browser.mjs").resolve()),
            cwd=frontend if (frontend / "node_modules").is_dir() else dist.parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            data = json.dumps(dict(url=url, password=password)).encode()
            result, _ = await asyncio.wait_for(proc.communicate(data), 90)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        check(proc.returncode == 0, ("Chromium", result.decode().strip()))
        await count(owner, 0)


if __name__ == "__main__":
    main(__doc__, dict(visibility=visibility, browser=browser, mutes=mutes, layouts=layouts))
