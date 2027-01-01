"""P2-06. Bounded live resets, native retries and opt-in execution metadata."""

import json

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN, eventually
from test_rust_live_scope import Live, latest, main


async def applied(h, label):
    """Wait until the ordered native reader has consumed preceding notifications."""
    await h.emit("thread/name/updated", threadName=label)

    async def renamed():
        return (await h.active({ACTIVE}))[0]["title"] == label

    await eventually(renamed)


async def detach(h):
    async with h.stream() as channel:
        check(latest(await channel.select(activity=True))["text"] == h.answer, "baseline")
        h.loaded.remove(ACTIVE)
        await h.emit("thread/closed")
        lost = await channel.live(reset=True)
        check(
            lost["turns"] == [] and "collaboration" not in lost and lost["activity"] is None, "stale metadata"
        )
        await h.delta("hidden")
        await channel.quiet()
        h.answer = "Returned"
        h.loaded.add(ACTIVE)
        await h.scan()
        fresh = await channel.live(reset=True)
        check(latest(fresh)["text"] == h.answer and len(fresh["turns"]) == 1, "stale reattachment")
    check(h.attached() == [ACTIVE, ACTIVE], "unexpected native reattachment")


async def start(h, turn, count, prefix, text="row"):
    items = [dict(type="agentMessage", id=f"{prefix}{i}", text=text + str(i)) for i in range(count)]
    await h.emit("turn/started", turn=dict(id=turn, status="inProgress", items=items))


async def bounds(h):
    await start(h, "many", 37, "m")
    await applied(h, "rows-ready")
    async with h.stream() as channel:
        view = await channel.select()
        check(
            len(view["turns"]) == 1
            and [it["id"] for it in view["turns"][0]["items"]] == [f"m{i}" for i in range(7, 37)],
            "30 latest chat items",
        )
    await start(h, "bulk", 4, "b", "汉" * 27000)
    await applied(h, "bytes-ready")
    async with h.stream() as channel:
        view = await channel.select()
        check(
            len(view["turns"]) == 1
            and [it["id"] for it in view["turns"][0]["items"]] == ["b2", "b3"]
            and latest(view)["text"] == "汉" * 27000 + "3",
            "UTF-8 byte budget",
        )
    for turn in ("third", "fourth"):
        await start(h, turn, 1, turn)
    await applied(h, "turns-ready")
    async with h.stream() as channel:
        check([t["id"] for t in (await channel.select())["turns"]] == ["third", "fourth"], "two latest turns")


async def retry(h):
    async def progress(turn=TURN):
        await h.emit(
            "error",
            turnId=turn,
            willRetry=True,
            error=dict(message="Reconnecting... 2/5", additionalDetails="hidden"),
        )

    async with h.stream() as channel:
        await channel.select()
        await progress("stale")
        await channel.quiet()
        for method in ("reasoning", "agent"):
            await progress()
            frame = await channel.live()
            check(
                frame["turns"][-1]["retryProgress"] == "2/5" and "hidden" not in json.dumps(frame),
                "retry metadata",
            )
            if method == "reasoning":
                await h.emit("item/reasoning/textDelta", turnId=TURN, itemId="think", delta="working")
            else:
                await h.delta(" ok")
            check((await channel.live())["turns"][-1]["retryProgress"] is None, "retry lingered")
        await progress()
        await channel.live()
        await h.emit(
            "turn/completed",
            turn=dict(id=TURN, status="failed", items=[], error=dict(message="final failure")),
        )
        failed = (await channel.live())["turns"][-1]
        check(
            failed["status"] == "failed"
            and failed["failureMessage"] == "final failure"
            and failed["retryProgress"] is None,
            "terminal failure",
        )
        await progress()
        await channel.quiet()
        await h.emit(
            "turn/completed",
            turn=dict(id="empty", status="failed", items=[], error=dict(message="empty failure")),
        )
        empty = (await channel.live())["turns"][-1]
        check(
            empty["id"] == "empty" and empty["failureMessage"] == "empty failure" and not empty["items"],
            "lost empty failure",
        )


async def begin_job(h, ident="job"):
    item = dict(
        id=ident,
        type="commandExecution",
        status="inProgress",
        command="fixture read",
        commandActions=[dict(type="read", name="fixture.txt")],
    )
    await h.emit("item/started", turnId=TURN, item=item)


async def output(h, text):
    await h.emit("item/commandExecution/outputDelta", turnId=TURN, itemId="job", delta=text)


async def activity(h):
    async with h.stream() as channel:
        check(
            (await channel.select(activity=True))["activity"] == dict(turnId=TURN, items=[]),
            "baseline activity",
        )
        await begin_job(h)
        frame = await channel.live()
        check(
            frame["activity"]["items"][-1]["id"] == "job" and frame["turns"][-1]["hasActivity"],
            "missing execution",
        )
        await output(h, "output")
        frame = await channel.live()
        check(frame["turns"] == [] and frame["activity"]["items"][-1]["output"] == "output", "mutated output")
        view = await channel.select()
        check("activity" not in view and "output" not in json.dumps(view), "execution not disabled")
        await output(h, "-more")
        await channel.quiet()
        for i in range(9):
            await begin_job(h, f"job{i}")
        await applied(h, "jobs-ready")
        frame = await channel.select(activity=True)
        check(
            [item["id"] for item in frame["activity"]["items"]] == [f"job{i}" for i in range(1, 9)],
            "eight latest activities",
        )


async def isolated(h):
    async with h.stream() as reader, h.stream() as inspector:
        await reader.select()
        await inspector.select(activity=True)
        await begin_job(h)
        check((await reader.live())["turns"][-1]["hasActivity"], "missing private activity hint")
        first = (await inspector.live())["activity"]["items"][-1]
        check(first["activityActions"] == [{"type": "read", "text": "fixture.txt"}], "activity label")
        text = ('字"\n\x01' * 7000) + "end"
        await output(h, text)
        preview = (await inspector.live())["activity"]["items"][-1]
        check(
            preview["output"] and text.startswith(preview["output"]) and preview["truncatedOutput"], "preview"
        )
        await reader.quiet()
        file = dict(
            type="fileChange",
            id="file",
            changes=[{"path": "fixture.txt", "diff": "added line", "kind": {"type": "update"}}],
        )
        mcp = dict(
            type="mcpToolCall",
            id="call",
            server="fixture",
            tool="inspect",
            arguments={"hidden": 1},
            result={"content": "hidden"},
        )
        for item in (file, mcp):
            await h.emit("item/started", turnId=TURN, item=item)
            frame = await inspector.live()
            check(not frame["turns"] and "hidden" not in json.dumps(frame), "tool event leaked raw context")
        tools = frame["activity"]["items"]
        check(
            tools[-2]["output"] == "added line" and tools[-1]["text"] == "fixture/inspect", "tool projections"
        )
        await reader.quiet()
        await h.emit("item/started", turnId=TURN, item=dict(id="p", type="plan", text="short plan"))
        for page in (reader, inspector):
            frame = await page.live()
            check(latest(frame)["type"] == "agentMessage" and latest(frame)["text"] == "short plan", "plan")
            check("activity" not in frame and "fixture read" not in json.dumps(frame), "activity repeated")


async def redaction(h):
    async with h.stream() as channel:
        await channel.select()
        for flag in (False, "true"):
            await h.emit("error", turnId=TURN, willRetry=flag, error=dict(message="Reconnecting... 2/3"))
            await channel.quiet()
        await h.emit("error", turnId=TURN, willRetry=True, error=dict(message="temporary details"))
        frame = await channel.live()
        check(frame["turns"][-1]["retryProgress"] == "" and "temporary" not in json.dumps(frame), "raw retry")
        await h.emit("error", turnId=TURN, willRetry=False, error=dict(message="not final"))
        frame = await channel.live()
        check(
            frame["turns"][-1]["retryProgress"] is None and "not final" not in json.dumps(frame), "non-final"
        )
        await h.emit(
            "turn/completed",
            turn=dict(
                id=TURN,
                status="failed",
                items=[],
                error={
                    "message": "Please retry later.\nAuthorization: synthetic\nnot public",
                    "additionalDetails": "not public",
                },
            ),
        )
        frame = await channel.live()
        check(frame["turns"][-1]["failureMessage"] == "Please retry later.", "safe final guidance")
        check(
            "not public" not in json.dumps(frame) and "Authorization" not in json.dumps(frame),
            "diagnostic leak",
        )


async def settings(h, mode):
    params = dict(model="synthetic", reasoning_effort="medium", developer_instructions=None)
    await h.emit(
        "thread/settings/updated",
        threadSettings=dict(
            model="synthetic", effort="medium", collaborationMode=dict(mode=mode, settings=params)
        ),
    )


async def collaboration(h):
    await h.emit("turn/completed", turn=dict(id=TURN, status="completed", items=[]))
    await applied(h, "idle")
    async with h.stream() as a, h.stream() as b:
        for channel in (a, b):
            check(
                (await channel.select())["collaboration"] == dict(mode=None, revision=None), "unverified mode"
            )
        await settings(h, "plan")
        left, right = await a.live(), await b.live()
        plan = left["collaboration"]
        check(
            left["turns"] == right["turns"] == []
            and plan == right["collaboration"]
            and plan["mode"] == "plan"
            and len(plan["revision"]) == 32,
            "idle plan projection",
        )
        await b.select(SAVED)
        await settings(h, "default")
        changed = (await a.live())["collaboration"]
        check(changed["mode"] == "default" and changed["revision"] != plan["revision"], "revision changed")
        await h.emit(
            "thread/settings/updated",
            threadSettings=dict(
                model="synthetic",
                effort="medium",
                collaborationMode=dict(
                    mode="plan",
                    settings=dict(
                        model="synthetic", reasoning_effort="medium", developer_instructions="nonstandard"
                    ),
                ),
            ),
        )
        unverified = await a.live()
        check(
            unverified["collaboration"] == {"mode": "plan", "revision": None}
            and "nonstandard" not in json.dumps(unverified),
            "unverified template",
        )
        await b.quiet()
    check(not h.calls("thread/settings/update"), "unexpected settings write")


if __name__ == "__main__":
    cases = (detach, bounds, retry, redaction, activity, isolated, collaboration)
    main({fn.__name__: fn for fn in cases}, Live)
