"""P5-08. Two stock workbenches, menu CAS, unknown receipts and shared layout."""

import asyncio
import hashlib
import json
from pathlib import Path

from rust_diff import check, db_snapshot
from rust_fixture import ACTIVE, ENROLL, question, success
from test_rust_admission import Target
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_intent import IntentHost
from test_rust_plan_browser import PlanHost, TURN
from test_rust_scopes import appearance
from test_rust_workspace_events import attach, pending
from test_rust_workspace_frames import main, profile


class LoadedHost(PlanHost):
    async def rpc(self, ws, method, p):
        if method == TURNS:
            cursor = p.get("cursor")
            if not cursor:
                data = await super().rpc(ws, method, p)
                return data | dict(nextCursor="previous")
            more = {"previous": "earlier", "earlier": "manual"}
            return dict(data=[turn(cursor)], nextCursor=more.get(cursor))
        if method == ITEMS:
            name = p.get("turnId", TURN)
            return page(name, [item(name + "-text", text="Line of text. " * 1800)])
        return await super().rpc(ws, method, p)


async def panels(root, binary, dist, port):
    async with (
        LoadedHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, central),
    ):
        link = success(await owner.post(ENROLL, json=host.enrollment(remember=False)))
        target = Target(owner, host, None, link)
        check(success(await target.resume(0, target.body()))["state"] == "confirmed", "attach")
        plan = [
            dict(step="one", status="completed"),
            dict(step="two", status="inProgress"),
            dict(step="three", status="pending"),
        ]
        thread = host.threads[0]
        await host.emit("turn/plan/updated", threadId=thread, turnId=TURN, plan=plan)
        initial = appearance(0, "dark")
        initial["settings"].update(
            statusFields=["model", "quota", "connection"],
            mutedSessions=[dict(target=t, threadId="shared") for t in ("west", "east")],
        )
        success(await owner.put("appearance", json=initial))
        before = db_snapshot(central)["operations"]
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_appearance_browser.mjs").resolve()),
            cwd=dist.parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        async def send(data):
            proc.stdin.write(json.dumps(data).encode() + b"\n")
            await proc.stdin.drain()

        async def stage(name):
            line = await proc.stdout.readline()
            check(line.strip() == name.encode(), ("missing browser stage", name))

        async def change_favorites(items):
            view = success(await owner.get("appearance"))
            view["settings"]["sessionMenuActions"] = items
            return success(await owner.put("appearance", json=view))

        try:
            async with asyncio.timeout(100):
                digest = hashlib.sha256((dist / "index.html").read_bytes()).hexdigest()
                await send(dict(url=url, password=password, digest=digest))
                await stage("supersede")
                # The browser's PUT has committed and its response is still withheld.
                # A distinct authenticated device commits a conflicting menu.
                view = success(await owner.get("appearance"))
                check(view["settings"]["sessionMenuActions"][-1] == "search", "lost PUT committed")
                revised = await change_favorites(["goal", "copyId"])
                await send(revised["revision"])
                await stage("rollover")
                await host.emit(
                    "turn/completed", threadId=thread, turn=dict(id=TURN, status="completed", items=[])
                )
                await host.emit(
                    "turn/started", threadId=thread, turn=dict(id="new", status="inProgress", items=[])
                )
                await send(True)
                await stage("complete")
                proc.stdin.close()
                check(await proc.wait() == 0, "browser completion")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        check(db_snapshot(central)["operations"] == before, "no new management receipt")
        for method in (
            "thread/setName",
            "thread/delete",
            "thread/archive",
            "thread/unarchive",
            "turn/start",
            "turn/steer",
            "turn/interrupt",
        ):
            check(not host.calls(method), "editing a menu executed an action")
        check(len(host.calls("thread/resume")) == 1, "only the test attachment")
        # Both backends can advertise one continuation after first paint. A
        # further page exists but requires explicit pagination in this view.
        cursors = {p.get("cursor") for p in host.calls(TURNS)}
        check("previous" in cursors and "manual" not in cursors, "no extra pagination for full rendering")
        final = success(await owner.get("appearance"))["settings"]
        check(final["planStageOrder"] == "forward", "reset other settings kept plan sort")


async def popup(root, binary, dist, port):
    async with (
        IntentHost(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, _, _),
    ):
        base, _ = await attach(host, owner)
        initial = appearance(0, "dark")
        initial["settings"]["autoInteractionPopup"] = True
        success(await owner.put("appearance", json=initial))
        host.pending = question()
        host.pending["params"]["questions"][0]["isOther"] = True
        await host.broadcast(host.pending)
        await pending(owner, base, [ACTIVE])
        digest = hashlib.sha256((dist / "index.html").read_bytes()).hexdigest()
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(Path(__file__).with_name("rust_appearance_browser.mjs").resolve()),
            cwd=dist.parent,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            data = json.dumps(dict(url=url, password=password, digest=digest, popup=True)).encode()
            result, _ = await asyncio.wait_for(proc.communicate(data), 45)
            check(proc.returncode == 0 and result.strip() == b"inline", "popup transition")
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        await pending(owner, base, [])
        check(len(host.responses) == 1, "one answer")
        response = host.responses[0]
        check(response["id"] == question()["id"], "same synthetic request")
        check(response["result"] == {"answers": {"value": {"answers": ["fixture"]}}}, "inline answer")


if __name__ == "__main__":
    main(__doc__, dict(panels=panels, popup=popup))
