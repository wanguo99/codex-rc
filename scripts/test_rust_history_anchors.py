"""P2-06 F16. Recover partial turns, preserve item identities, and open independent text previews."""

from codex_rc.domain import MAX_TEXT, TRANSCRIPT_PAGE_BYTES

from rust_diff import check
from rust_fixture import success
from test_rust_history_continuation import Continuation, fetch, main, reply, search
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_reading_position import FIRST, refused

DETAIL = "thread/items/read"
SHIFTS = {"inserted": 1, "boundary": 2, "lost": 3}
SOURCE = "开头" + ("一🙂\n" * 10500) + "needle" + ("结尾" * 16000)


class Anchors(Continuation):
    shift = 0
    full = False
    bad_metadata = True

    async def rpc(self, ws, method, p):
        if method == TURNS:
            names = ["head", "middle", "old"]
            if self.mode in SHIFTS:
                names = [f"fresh-{n}" for n in range(self.shift)] + ["head", "middle"]
            if self.mode in ("preview", "trim", "metadata"):
                names = ["head"]
            if self.mode == "prefetch" and self.full:
                names = ["head"]
            n = int(p.get("cursor") or 0)
            check(0 <= n < len(names), "metadata cursor")
            return {"data": [turn(names[n])], "nextCursor": str(n + 1) if n + 1 < len(names) else None}
        if method == DETAIL:
            check(ws in self.readers, "private detail channel")
            if self.mode == "output":
                return page(
                    "head", [item("anchor", "commandExecution", command="synthetic", aggregatedOutput=SOURCE)]
                )
            return page("head", [item("hit", text=SOURCE)])
        if method != ITEMS:
            return await super().rpc(ws, method, p)
        check(ws in self.readers, "history item stream")
        ident = p.get("turnId", "head")
        pos = p.get("cursor")
        if self.mode == "duplicates":
            if not pos:
                return page(ident, [reply("same"), item("empty", text="")], "overlap")
            return page(
                ident,
                [
                    item("same", text="outdated"),
                    item("plan", "plan", text="earlier"),
                    item("skip", "unknown"),
                ],
            )
        if self.mode in SHIFTS or self.mode == "trim":
            # Keep the producer's item cursor independent of its turn index.
            start = int(pos or 0)
            end = min(31, start + p["limit"])
            rows = []
            for n in range(start, end):
                name = str(30 - n)
                text = ('示例"\n' * 4000) if self.mode == "trim" else f"{ident}-{name}"
                rows.append(item(name, text=text))
            return page(ident, rows, str(end) if end < 31 else None)
        if self.mode == "output":
            return page(
                ident,
                [
                    item(
                        "anchor",
                        "commandExecution",
                        command="synthetic" * 700,
                        aggregatedOutput=SOURCE,
                        status="completed",
                    )
                ],
            )
        if self.mode == "metadata":
            return page(
                ident, [item("anchor", text="safe", status="x" * 9000 if self.bad_metadata else "completed")]
            )
        if self.mode == "prefetch":
            # The oversized producer page has no remaining item cursor, but
            # the byte budget still prevents prefetching another turn.
            if self.full:
                return page(ident, [reply("end")])
            return page(ident, [reply("end"), item("padding", "unknown", data="x" * (2 * 1024 * 1024))])
        if self.mode == "preview":
            return page(ident, [item("hit", text=SOURCE)])
        raise AssertionError("unexpected item projection")


async def shifted(w):
    first = await fetch(w)
    check(len(first["turns"][0]["items"]) == 30 and not first.get("prefetchOlder"), "partial head")
    start_turn = len(w.host.calls(TURNS))
    start_item = len(w.host.calls(ITEMS))
    w.host.shift = SHIFTS[w.host.mode]
    response = await w.peer.get(w.thread() + "/transcript", params={"cursor": first["nextCursor"]})
    calls = w.host.calls(TURNS)[start_turn:]
    check(
        [p.get("cursor") for p in calls] == [None, "1", "2"][: 1 + w.host.shift],
        "bounded metadata relocation",
    )
    items = w.host.calls(ITEMS)[start_item:]
    if w.host.mode == "lost":
        refused(response, 409)
        check(not items, "no body lookup past the three-turn bound")
    else:
        result = success(response)
        check(
            len(items) == 1 and items[0]["turnId"] == "head" and items[0]["cursor"] == "30",
            "recovered item position",
        )
        check(result["turns"][0]["items"][0]["text"] == "head-0", "same original turn")
        check(
            (await fetch(w, cursor=result["nextCursor"]))["turns"][0]["id"] == "middle",
            "older metadata position",
        )


async def duplicates(w):
    head = await fetch(w)
    check(
        head.get("prefetchOlder") and len(w.host.calls(TURNS)) == 1,
        "caller may prefetch after one complete turn",
    )
    earlier = await fetch(w, cursor=head["nextCursor"])
    turns = earlier["turns"] + head["turns"]
    check([t["id"] for t in turns] == ["old", "middle", "head"], "ascending history")
    for row in turns:
        check(
            [(i["id"], i["text"]) for i in row["items"]] == [("plan", "earlier"), ("same", "same")],
            "deduplicated within each turn",
        )
        check(all(i["type"] == "agentMessage" for i in row["items"]), "normalized chat only")
    check(not earlier.get("nextCursor") and not earlier.get("prefetchOlder"), "no additional turn")


async def trim(w):
    path = w.thread() + "/transcript"
    rows = []
    params = {}
    for _ in range(2):
        response = await w.owner.get(path, params=params)
        view = success(response)
        check(len(response.content) <= TRANSCRIPT_PAGE_BYTES, "bounded encoded response")
        rows = view["turns"][0]["items"] + rows
        params = {"cursor": view.get("nextCursor")}
    check(
        not params["cursor"] and [i["id"] for i in rows] == list(map(str, range(31))), "all anchors retained"
    )
    check(all(i.get("truncatedText") and i["text"] for i in rows), "each preview reduced")


async def output(w):
    response = await w.owner.get(w.thread() + "/turns/head/activity", params=dict(limit=50))
    (projected,) = success(response)["items"]
    check(
        projected["id"] == "anchor" and len(response.content) <= TRANSCRIPT_PAGE_BYTES,
        "activity anchor retained",
    )
    check(
        projected.get("truncatedText") and projected.get("truncatedOutput"),
        "both fields share the activity budget",
    )
    check(
        projected["text"] and projected["output"] and SOURCE.startswith(projected["output"]),
        "both previews available",
    )
    params = dict(turnId="head", field="output", offset=len(projected["output"]))
    restored = success(await w.peer.get(w.thread() + "/items/anchor", params=params))
    check(SOURCE.startswith(projected["output"] + restored["text"]), "continuation at the displayed offset")


async def metadata(w):
    refused(await w.owner.get(w.thread() + "/transcript"), 409)
    w.host.bad_metadata = False
    result = await fetch(w)
    check(result["turns"][0]["items"][0]["id"] == "anchor", "same anchor after corrected upstream response")
    check(all(not c.get("cursor") for c in w.host.calls(ITEMS)), "no implicit cursor advance")


async def prefetch(w):
    exhausted = await fetch(w)
    check(
        exhausted.get("nextCursor") and not exhausted.get("prefetchOlder"),
        "no permission after byte exhaustion",
    )
    w.host.full = True
    last = await fetch(w)
    check(not last.get("nextCursor") and not last.get("prefetchOlder"), "no older turn")
    check(len(w.host.calls(TURNS)) == len(w.host.calls(ITEMS)) == 2, "one read per opening")


async def preview(w):
    await w.start()
    before = await fetch(w)
    shown = before["turns"][0]["items"][0]
    check(shown["truncatedText"] and "needle" not in shown["text"], "hit outside visible preview")
    hit = success(await search(w, "needle"))["matches"][0]
    check(hit["turnId"] == "head" and hit["itemId"] == "hit", "matched exact identity")
    prior = (len(w.host.calls(TURNS)), len(w.host.calls(ITEMS)))
    text = ""
    path = w.thread() + "/items/hit"
    for offset in range(0, len(SOURCE), MAX_TEXT):
        part = success(await w.peer.get(path, params=dict(turnId="head", offset=offset)))
        expected = offset + MAX_TEXT if offset + MAX_TEXT < len(SOURCE) else None
        check((part["nextOffset"], part["totalLength"]) == (expected, len(SOURCE)), "Unicode scalar offsets")
        text += part["text"]
    check(text == SOURCE, "independent full text")
    refused(await w.owner.get(path, params=dict(turnId="other")), 404)
    refused(await w.owner.get(w.thread() + "/items/different", params=dict(turnId="head")), 404)
    check((len(w.host.calls(TURNS)), len(w.host.calls(ITEMS))) == prior, "no transcript requery")
    check(len(w.host.calls(DETAIL)) == 5 and success(await w.read()) == FIRST, "no implicit bookmark changes")


if __name__ == "__main__":
    main(
        __doc__,
        Anchors,
        dict(
            inserted=shifted,
            boundary=shifted,
            lost=shifted,
            duplicates=duplicates,
            trim=trim,
            metadata=metadata,
            output=output,
            prefetch=prefetch,
            preview=preview,
        ),
    )
