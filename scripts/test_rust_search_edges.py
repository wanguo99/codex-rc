"""P2-05. Compare Unicode matching, native search boundaries and sparse clocks."""

from rust_diff import check
from rust_fixture import success
from test_rust_history_continuation import Continuation, main, search
from test_rust_history_pages import ITEMS, TURNS, item, page
from test_rust_reading_position import refused


class Index(Continuation):
    indexed = False
    entries = None

    def meta(self, thread):
        data = super().meta(thread)
        if self.indexed:
            data["recencyAt"] = 1
        return data

    async def rpc(self, ws, method, p):
        if method != ITEMS:
            return await super().rpc(ws, method, p)
        check(ws in self.readers and p["deferImages"] and p["sortDirection"] == "desc", "private item index")
        self.attempts.append((ws, p))
        if self.entries is not None:
            return self.entries
        if self.mode == "unicode":
            return page(
                "t",
                [
                    item("literal", text="ﬅ K ſ İ ς ΰ"),
                    item("fold", text="selected STRASSE Ꭰ ẞ ﬃ ı-"),
                    item("apart", text="outside"),
                ],
            )
        if self.mode == "boundaries":
            return page("t", [item("command", "commandExecution", command="absent")], "repeat")
        pos = int(p.get("cursor") or "0")
        rows = [
            item("reply", text="reply", completedAtMs=9001),
            item("tool", "commandExecution", completedAtMs=8090),
            item("ask", "userMessage", content=[dict(type="text", text="ask")], startedAtMs=2002),
        ]
        return page("t", [rows[pos]], str(pos + 1))


async def unicode(w):
    for query, keywords, expected in (
        ("ﬆ K S ı Σ ΰ", False, ["literal"]),
        ("straße", False, []),
        ("Straße\u3000selected ꭰ ss ffi", True, ["fold"]),
        ("selected i-", True, []),
        ("outside STRASSE", True, []),
        ("選" * 300, False, []),
    ):
        data = success(await search(w, query, keywords=keywords))
        check([m["itemId"] for m in data["matches"]] == expected, ("Unicode match", query))
    w.host.entries = page(
        "t",
        [
            item("in", text="字" * 99999 + "終"),
            item("out", text="字" * 100000 + "終"),
            item("", text="終"),
        ],
    )
    data = success(await search(w, "終"))
    check(data["partialCount"] == 1 and data["scanned"] == 3, "codepoint limit and missing ID")
    check([m["excerpt"] for m in data["matches"]] == ["字" * 100 + "終"], "bounded suffix")


async def boundaries(w):
    first = success(await search(w, "absent"))
    check(not first["matches"] and first["nextCursor"], "unfinished tool page")
    cursor = first["nextCursor"]
    changed = ("B" if cursor[0] == "A" else "A") + cursor[1:]
    refused(await search(w, "absent", cursor=changed), 409)
    refused(await search(w, "absent", cursor="x" * 16385), 422)
    check(len(w.host.attempts) == 1, "invalid continuation reached peer")
    stalled = await search(w, "absent", cursor=cursor)
    refused(stalled, 409)
    check(stalled.json()["detail"] == "历史搜索游标未推进。", "repeated cursor")
    w.host.entries = page(
        "t",
        [
            item("large", "unknown", payload="a" * (2 * 1024 * 1024)),
            item("one", text="absent"),
            item("two", text="next"),
            item("three", text="last"),
        ],
        "remaining",
    )
    result = success(await search(w, "absent"))
    check(
        result["scanned"] == 4 and result["nextCursor"] and result["matches"][0]["itemId"] == "one",
        "whole page",
    )
    check(len(w.host.attempts) == 3, "page consumed byte budget")


async def clocks(w):
    for indexed, expected in ((False, 2.002), (True, None)):
        w.host.indexed = indexed
        w.host.attempts.clear()
        data = success(await w.owner.get(w.thread() + "/message-time"))
        check((data["lastMessageAt"], data["lastInputAt"]) == (9.001, expected), "clock priority")
        calls = [p for _, p in w.host.attempts]
        check([p["limit"] for p in calls] == ([4] if indexed else [4, 16, 16]), "clock limit")
        check("cursor" not in calls[0], "initial clock lookup omits cursor")
    check(not w.host.calls(TURNS), "clock reading used unrelated turn timestamps")


if __name__ == "__main__":
    main(__doc__, Index, {case.__name__: case for case in (unicode, boundaries, clocks)})
