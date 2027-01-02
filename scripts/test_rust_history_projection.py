"""P2-06. Exact preview budgets and anchor preservation on a synthetic read-only peer."""

import json

from codex_rc.async_questions import END, START, question_identity
from codex_rc.domain import TRANSCRIPT_PAGE_BYTES, budget_item, display_item, transcript_item

from rust_diff import check
from rust_fixture import ACTIVE, success
from test_rust_history_anchors import Anchors, SOURCE
from test_rust_history_continuation import fetch, main
from test_rust_history_pages import ITEMS, TURNS, item, page, turn
from test_rust_reading_position import refused


BODY = (
    START
    + json.dumps(
        [dict(questionItemId=question_identity("q", i), question=f"Q{i}", answer=f"A{i}") for i in range(2)]
    )
    + END
)


def messages():
    return [
        item("answer", text='繁體📖\n"\x01' * 6500),
        item("proposal", "plan", text="汉🙂" * 16000),
        item(
            "prompt",
            "userMessage",
            clientId="echo",
            content=[
                dict(type="text", text="literal [image]\nline"),
                dict(type="image", url="private-image"),
                dict(type="text", text="文" * 31000),
            ],
        ),
    ]


def expected(raw, limit):
    return budget_item(transcript_item(display_item(raw)), limit)


class Projection(Anchors):
    async def rpc(self, ws, method, p):
        if self.mode == "mixed" and method == ITEMS:
            rows = [
                item("m", "mcpToolCall", server="s", tool="t", arguments={"private": True}),
                item("f", "fileChange", changes=[dict(path="x", diff="+a")]),
                item("a", text="chat"),
                item("c", "commandExecution", command="pwd", exitCode=0),
            ]
            start = int(p.get("cursor") or 0)
            end = start + p["limit"]
            return page("head", rows[start:end], str(end) if end < len(rows) else None)
        if self.mode == "answers":
            if method == TURNS:
                return {"data": [turn("head") | dict(startedAt=110, completedAt=115)]}
            if method == ITEMS:
                return page(
                    "head",
                    [
                        item("a", text=BODY),
                        item("literal", "userMessage", content=[dict(type="text", text="quote " + BODY)]),
                        item("u", "userMessage", content=[dict(type="text", text=BODY)]),
                    ],
                )
        if self.mode == "repeat":
            if method == TURNS:
                index = int(p.get("cursor") or 0)
                key = "head" if index == self.shift else f"new-{index}"
                return {"data": [turn(key)], "nextCursor": str(index + 1) if index < self.shift else None}
            if method == ITEMS:
                check(p["turnId"] == "head", "displaced turn must not supply a body")
                start = int(p.get("cursor") or 0)
                end = min(start + p["limit"], 61)
                rows = [item(str(n), text=str(n)) for n in range(60 - start, 60 - end, -1)]
                return page("head", rows, str(end) if end < 61 else None)
        if self.mode == "sparse":
            if method == TURNS:
                return {"data": [turn("head")]}
            if method == ITEMS:
                return page(
                    "head",
                    [
                        {"type": "unknown"},
                        {"type": "userMessage", "content": [dict(type="text", text="no anchor")]},
                        item("replayed", text=""),
                        item("replayed", text="first usable"),
                    ],
                )
        if self.mode == "version":
            if method == TURNS:
                return {"data": [turn("head")]}
            if method == ITEMS:
                return page("head", messages())
        if self.mode == "page_cap":
            if method == TURNS:
                return {
                    "data": [turn("head") | dict(status="wide" * 66000 if self.bad_metadata else "completed")]
                }
            if method == ITEMS:
                return page("head", [item("anchor", text="after")])
        if self.mode == "retry":
            if method == TURNS:
                return {"data": [turn("head")], "nextCursor": "prior"}
            if method == ITEMS:
                n = int(p.get("cursor") or "0")
                return page("head", [item("hidden", "unknown")], str(n + 1) if n < 23 else None)
        return await super().rpc(ws, method, p)


async def repeat(w):
    params = {}
    ordered = []
    for shift in (0, 2, 4):
        w.host.shift = shift
        start = len(w.host.calls(TURNS))
        result = await fetch(w, **params)
        probed = w.host.calls(TURNS)[start:]
        expected = {0: [None], 2: [None, "1", "2"], 4: ["2", "3", "4"]}
        check([row.get("cursor") for row in probed] == expected[shift], "anchor follows each displacement")
        ordered = [int(row["id"]) for row in result["turns"][0]["items"]] + ordered
        params = {"cursor": result.get("nextCursor")}
    check(ordered == list(range(61)) and not params["cursor"], "all messages across both moves")


async def sparse(w):
    view = await fetch(w)
    (anchor,) = view["turns"][0]["items"]
    check(
        (anchor["id"], anchor["text"]) == ("replayed", "first usable"),
        "empty or missing anchors do not hide later items",
    )


async def version(w):
    view = await fetch(w)
    items = view["turns"][0]["items"]
    check(len(items) == 3, "all anchors")
    for source, row in zip(reversed(messages()), items, strict=True):
        projection = expected(source, 30)
        check(
            row.get("contentVersion") == projection.get("contentVersion"),
            "producer version for agent text only",
        )
        check(all(row.get(k) == v for k, v in projection.items()), "exact per-item UTF-8 budget")
    check(items[0]["imageLines"] == [2] and "private-image" not in str(items), "only native image positions")


async def answers(w):
    (row,) = (await fetch(w))["turns"]
    check(row["durationMs"] == 5000, "native clock fallback")
    check(
        [(message["type"], message["text"]) for message in row["items"]]
        == [
            ("userMessage", "> Q0\n\nA0\n\n> Q1\n\nA1"),
            ("userMessage", "quote " + BODY),
            ("agentMessage", BODY),
        ],
        "only whole user replies are projected",
    )


async def mixed(w):
    url = w.thread() + "/turns/head/activity"
    a = success(await w.owner.get(url, params=dict(limit=2)))
    q = dict(limit=2, cursor=a["nextCursor"])
    before = len(w.host.calls(ITEMS))
    for path, args in [(url, dict(q, archived=True)), (url.replace("/head/", "/old/"), q)]:
        refused(await w.peer.get(path, params=args), 409)
    check(len(w.host.calls(ITEMS)) == before, "mismatched cursor read items")
    b = success(await w.peer.get(url, params=q))
    rows = b["items"] + a["items"]
    check(not b.get("nextCursor") and [r["id"] for r in rows] == ["c", "f", "m"], "activity order")
    check("private" not in str(rows), "private arguments")


async def output(w):
    response = await w.owner.get(w.thread() + "/turns/head/activity", params=dict(limit=50))
    (row,) = success(response)["items"]
    raw = item(
        "anchor", "commandExecution", command="synthetic" * 700, aggregatedOutput=SOURCE, status="completed"
    )
    check(len(response.content) <= TRANSCRIPT_PAGE_BYTES, "activity envelope")
    check(
        all(row.get(k) == v for k, v in expected(raw, 50).items()), "exact shared command and output budget"
    )
    check(
        row["truncatedOutput"] and row["truncatedText"] and row["text"] and row["output"], "usable previews"
    )
    check(
        "contentVersion" not in row and not w.host.calls("thread/items/read"),
        "no extra reads or agent version",
    )

    w.host.saved.remove(ACTIVE)
    path = w.thread() + "/turns/head/activity"
    before = len(w.host.calls(ITEMS))
    refused(await w.owner.get(path), 404)
    check(len(w.host.calls(ITEMS)) == before, "unauthorized activity")
    for flag in ("1", "yes", "True"):
        view = success(await w.owner.get(path, params=dict(limit=50, archived=flag)))
        check(view["items"] == [row], "archived activity scope")


async def page_cap(w):
    refused(await w.owner.get(w.thread() + "/transcript"), 409)
    w.host.bad_metadata = False
    after = await fetch(w)
    check(after["turns"][0]["items"][0]["id"] == "anchor", "oversized envelope did not consume the anchor")


async def retry(w):
    first = await fetch(w)
    check(not first.get("prefetchOlder") and first["nextCursor"], "no speculative read after count budget")
    check(len(w.host.calls(ITEMS)) == 24 and len(w.host.calls(TURNS)) == 1, "one opening turn only")


if __name__ == "__main__":
    main(
        __doc__,
        Projection,
        dict(
            answers=answers,
            repeat=repeat,
            sparse=sparse,
            version=version,
            mixed=mixed,
            output=output,
            page_cap=page_cap,
            retry=retry,
        ),
    )
