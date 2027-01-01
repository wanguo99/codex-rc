"""P2-07. Distinguish suffixes, replacements and sliding transcript windows."""

import asyncio

from codex_rc.server.live_transcript import live_patch
from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN
from test_rust_live_projection import start
from test_rust_live_scope import Live, latest, main


def patch_item(frame, ident):
    check(
        len(frame["turns"]) == 1
        and frame["turns"][0]["id"] == TURN
        and len(frame["turns"][0]["items"]) == 1
        and latest(frame)["id"] == ident,
        "expected one item patch",
    )
    return latest(frame)


async def rewrite(h):
    async with h.stream() as channel:
        initial = await channel.select()
        check(latest(initial)["text"] == h.answer, "baseline")
        for text in ("答", "🖊️", "\nline"):
            await h.delta(text)
            item = patch_item(await channel.live(), "answer")
            check(item["delta"] == text and "text" not in item, "repeated prefix")
        await h.item("answer", "Correction")
        changed = patch_item(await channel.live(), "answer")
        check(changed["text"] == "Correction" and "delta" not in changed, "rewrite was appended")
        await h.item("extra", "New")
        check(patch_item(await channel.live(), "extra")["text"] == "New", "missing item")
        view = await channel.select()
        check(
            [it["text"] for it in view["turns"][-1]["items"]] == ["Correction", "New"],
            "old suffix survived replacement",
        )
    check(h.attached() == [ACTIVE], "rewrite resumed native state")


async def metadata(h):
    async with h.stream() as channel:
        await channel.select()
        await h.delta(" new")
        await channel.live()
        item = dict(
            type="agentMessage", id="answer", text=h.answer + " new", startedAtMs=10000, completedAtMs=20000
        )
        await h.emit("item/completed", turnId=TURN, item=item)
        changed = patch_item(await channel.live(), "answer")
        check(
            changed["status"] == "completed"
            and changed["completedAtMs"] == 20000
            and changed.get("delta") == ""
            and "text" not in changed,
            "metadata-only update resent text",
        )
        await h.emit("item/completed", turnId=TURN, item=item)
        await channel.quiet()


async def append(h):
    async with h.stream() as channel:
        await channel.select()
        await start(h, "second", 1, "s")
        next_frame = await channel.live()
        check(
            [turn["id"] for turn in next_frame["turns"]] == ["second"]
            and latest(next_frame)["text"] == "row0",
            "existing turn unnecessarily repeated",
        )
        await start(h, "third", 1, "t")
        shifted = await channel.live(reset=True)
        check(
            [turn["id"] for turn in shifted["turns"]] == ["second", "third"]
            and latest(shifted)["id"] == "t0",
            "stale window survived shift",
        )


async def snapshots(h):
    """Derive every expected patch from two fresh views on an independent page."""
    async with h.stream() as reader, h.stream() as observer:
        before = (await reader.select())["turns"]
        check((await observer.select())["turns"] == before, "independent initial baseline")
        check("contentVersion" not in before[-1]["items"][-1], "internal message version in snapshot")

        async def compare(change, reset=False):
            nonlocal before
            # Keep the observer on a dormant thread during the mutation. Its
            # next view must be a full snapshot, independent of reader state.
            check((await observer.select(SAVED))["turns"] == [], "background reader")
            await change
            actual = await reader.live(reset=reset)
            after = (await observer.select())["turns"]
            check(
                all(
                    "contentVersion" not in item
                    for turn in [*actual["turns"], *after]
                    for item in turn["items"]
                ),
                "internal message version in patch or snapshot",
            )
            expected = live_patch(before, after)
            check(
                expected == {"reset": actual["reset"], "turns": actual["turns"]},
                "wire patch differs from the reference projection diff",
            )
            before = after
            return actual

        for suffix in ('"\\\n', "你🙂", "e\u0301"):
            await compare(h.delta(suffix))
        meta = await compare(h.emit("model/rerouted", turnId=TURN, toModel="observed"))
        check(meta["turns"][0]["items"] == [], "turn metadata echoed a message")
        await compare(h.item("answer", "shorter"))
        await compare(start(h, "many", 29, "s"))
        await compare(h.item("s29", "last", turn="many"), reset=True)
        shifted = await compare(h.item("s30", "new tail", turn="many"), reset=True)
        check([i["id"] for i in shifted["turns"][0]["items"]] == [f"s{i}" for i in range(1, 31)], "tail")
        await reader.quiet()
    check(h.attached() == [ACTIVE], "independent snapshots resumed history")


async def burst(h):
    chunks = [f'第 {n} 行："💬"\n' for n in range(1, 101)]
    expected = "".join(chunks)

    async def collect(page):
        # Publications may coalesce on each connection independently. A
        # distinct delivery schedule cannot add, drop or repeat a character.
        result = ""
        async with asyncio.timeout(10):
            while result != expected:
                item = patch_item(await page.live(), "answer")
                check(item.get("delta") and "text" not in item, "expected a growing suffix")
                result += item["delta"]
                check(expected.startswith(result), "non-contiguous or duplicate suffix")

    async with h.stream() as left, h.stream() as right:
        for page in (left, right):
            check(latest(await page.select())["text"] == h.answer, "same initial reply")
        for chunk in chunks:
            await h.delta(chunk)
        await asyncio.gather(collect(left), collect(right))
        await h.item("answer", h.answer + expected)
        for page in (left, right):
            item = patch_item(await page.live(), "answer")
            check(item.get("delta") == "" and item["status"] == "completed", "terminal metadata")
            check(latest(await page.select())["text"] == h.answer + expected, "progress vs. new snapshot")
        await asyncio.gather(left.quiet(), right.quiet())
    check(h.attached() == [ACTIVE], "burst opened another native session")


if __name__ == "__main__":
    main({fn.__name__: fn for fn in (rewrite, metadata, append, snapshots, burst)}, Live)
