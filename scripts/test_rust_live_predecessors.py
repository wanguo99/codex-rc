"""P2-09. Validate server-side WSS sequence links and reset reasons.

The test client explicitly reselects after a deliberately skipped frame. UI
deduplication and gap handling are separate workbench browser assertions.
"""

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, workbench
from test_rust_live_negotiation import initial
from test_rust_live_projection import applied, begin_job, output, settings, start
from test_rust_live_scope import Live, Stream, latest, main


async def patch(channel, stream, base, *, metadata=False):
    frame = await channel.live()
    check(
        frame["streamId"] == stream
        and frame["baseSeq"] == base
        and frame["seq"] == base + (0 if metadata else 1)
        and "resetReason" not in frame
        and bool(frame["turns"]) is not metadata,
        "broken patch predecessor",
    )
    return frame


async def reset(channel, stream, seq, reason):
    frame = await channel.live(reset=True)
    check(
        frame["streamId"] == stream
        and frame["seq"] == seq
        and "baseSeq" not in frame
        and frame["resetReason"] == reason,
        "wrong reset link or reason",
    )
    return frame


async def progress(h):
    async with h.stream() as channel:
        stream = (await initial(channel, activity=True))["streamId"]
        # First activity changes the hasActivity flag on the projected turn.
        await begin_job(h)
        first = await patch(channel, stream, 1)
        check(first["turns"][-1]["hasActivity"], "missing turn flag")
        for text in ("one", "two"):
            await output(h, text)
            frame = await patch(channel, stream, 2, metadata=True)
            check(frame["activity"]["items"][-1]["output"].endswith(text), "activity projection")
        await h.delta(" body")
        check(latest(await patch(channel, stream, 2))["delta"] == " body", "text after activity")
        await settings(h, "plan")
        mode = await patch(channel, stream, 3, metadata=True)
        check(mode["collaboration"]["mode"] == "plan", "missing collaboration")
        await h.delta(" more")
        check(latest(await patch(channel, stream, 3))["delta"] == " more", "text after collaboration")


async def pressure(h):
    # The text slice is just under 208 KiB. A long failure message and
    # eight execution previews share the rest of the frame.
    await h.emit(
        "turn/completed",
        turn=dict(id="failed", status="failed", items=[], error=dict(message="字" * 2750)),
    )
    items = [dict(id=f"m{i}", type="agentMessage", text="x" * 30000) for i in range(7)]
    items.extend(
        dict(id=f"job{i}", type="commandExecution", command="fixture", status="inProgress") for i in range(8)
    )
    await h.emit("turn/started", turn=dict(id="large", status="inProgress", items=items))
    await applied(h, "ready")
    async with h.stream() as channel:
        original = await initial(channel, activity=True)
        stream = original["streamId"]
        check(
            len(original["turns"][-1]["items"]) == 7 and len(original["turns"][0]["failureMessage"]) == 2750,
            "missing large baseline",
        )
        for i in range(8):
            await h.emit(
                "item/commandExecution/outputDelta",
                turnId="large",
                itemId=f"job{i}",
                delta="out" * 3000,
            )
            frame = await patch(channel, stream, 1, metadata=True)
            tool = frame["activity"]["items"][i]
            check(tool["truncatedOutput"] and tool["output"].startswith("out"), "unbounded preview")
        again = await initial(channel, activity=True)
        check(again["turns"] == original["turns"], "activity evicted chat on reset")
        check(len(again["activity"]["items"]) == 8, "lost tool previews")


async def missing(h):
    async with h.stream() as channel:
        view = await initial(channel)
        stream = view["streamId"]
        await h.delta(" first")
        skipped = await patch(channel, stream, 1)
        await h.delta(" second")
        following = await patch(channel, stream, skipped["seq"])
        check(
            following["baseSeq"] != view["seq"] and latest(following)["delta"] == " second",
            "skipped patch appeared contiguous",
        )
        fresh = await initial(channel)
        check(
            fresh["streamId"] != stream and latest(fresh)["text"] == h.answer + " first second",
            "bad fallback snapshot",
        )
        await h.delta(" last")
        check(latest(await patch(channel, fresh["streamId"], 1))["delta"] == " last", "continued old stream")
        await channel.quiet()


async def windows(h):
    await start(h, "long", 30, "a")
    await applied(h, "window-ready")
    async with h.stream() as channel:
        original = await initial(channel)
        stream = original["streamId"]
        check(latest(original)["id"] == "a29", "window baseline")
        await h.item("extra", "extra", turn="long")
        shifted = await reset(channel, stream, 2, "window")
        check(
            [it["id"] for it in shifted["turns"][-1]["items"]] == [f"a{i}" for i in range(1, 30)] + ["extra"],
            "window did not slide one item",
        )
        # One native notification atomically displaces the entire bounded tail.
        # A common turn ID without a common item ID cannot prove continuity.
        await start(h, "long", 30, "b")
        replaced = await reset(channel, stream, 3, "gap")
        check(
            replaced["turns"][-1]["id"] == "long"
            and [it["id"] for it in replaced["turns"][-1]["items"]] == [f"b{i}" for i in range(30)],
            "false continuity on disjoint slices",
        )
        # Same 30 item IDs, all from a *different* turn.
        await start(h, "other", 30, "b")
        changed = await reset(channel, stream, 4, "gap")
        check(len(changed["turns"]) == 1 and changed["turns"][0]["id"] == "other", "cross-turn anchor")


async def devices(h):
    async with (
        h.another_device() as peer,
        h.stream() as left,
        workbench(peer, h.url, h.state, peer.headers["X-RC-Device"]) as ws,
    ):
        check(peer.headers["X-RC-Device"] != h.client.headers["X-RC-Device"], "shared device identity")
        right = Stream(ws, h)
        hello = await right.read()
        check(
            hello["type"] == "targets.changed" and hello["targets"][right.target]["epoch"] == h.epoch,
            "device epoch",
        )
        right.recovery = hello.get("transcriptRecoveryV1") is True
        a = (await initial(left))["streamId"]
        b = (await initial(right))["streamId"]
        check(a != b, "shared predecessor")
        await h.delta(" first")
        for channel, stream in ((left, a), (right, b)):
            check(latest(await patch(channel, stream, 1))["delta"] == " first", "missed first")
        fresh = await initial(left)
        c = fresh["streamId"]
        check(c not in (a, b) and latest(fresh)["text"] == h.answer + " first", "shared reset")
        await h.delta(" second")
        check(latest(await patch(left, c, 1))["delta"] == " second", "wrong renewed stream")
        check(latest(await patch(right, b, 2))["delta"] == " second", "reset other device")
        hidden = await initial(right, thread=SAVED)
        check(not hidden["turns"], "unexpected history access")
        await h.delta(" third")
        check(latest(await patch(left, c, 2))["delta"] == " third", "changed other selection")
        await right.quiet()
        back = await initial(right)
        check(
            back["streamId"] not in (a, b, c, hidden["streamId"])
            and latest(back)["text"] == h.answer + " first second third",
            "missed the current tail",
        )
        await left.quiet()
    check(h.attached() == [ACTIVE], "selection replayed resume")


async def reattach(h):
    async with h.stream() as channel:
        stream = (await initial(channel))["streamId"]
        h.loaded.remove(ACTIVE)
        await h.emit("thread/closed")
        check((await reset(channel, stream, 2, "reattach"))["turns"] == [], "stale frame after detach")
        h.loaded.add(ACTIVE)
        await h.scan()
        fresh = await reset(channel, stream, 3, "reattach")
        check(latest(fresh)["text"] == h.answer, "missing identical reattachment")
        await h.delta(" next")
        check(latest(await patch(channel, stream, 3))["delta"] == " next", "reattached predecessor")
    check(h.attached() == [ACTIVE, ACTIVE], "replayed native resume")


if __name__ == "__main__":
    main({fn.__name__: fn for fn in (progress, missing, windows, reattach, devices, pressure)}, Live)
