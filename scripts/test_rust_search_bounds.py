"""P2-04. Verify archived item clocks and Unicode search scope over real isolated HTTPS."""

from uuid import uuid4

from rust_diff import check
from rust_fixture import ENROLL, SAVED, login, success
from test_rust_history_pages import History, ITEMS, TURNS, item, page
from test_rust_reading_position import refused
from test_rust_workspace_frames import main, profile


class Search(History):
    def __init__(self, root):
        super().__init__(root, "bounds")
        self.archived = str(uuid4())
        self.archive.add(self.archived)

    async def rpc(self, ws, method, params):
        if method != ITEMS:
            return await super().rpc(ws, method, params)
        check(
            params["threadId"] == self.archived
            and params["deferImages"]
            and params["sortDirection"] == "desc"
            and not params.get("turnId"),
            "history scope",
        )
        cursor = params.get("cursor")
        if cursor == "again":
            return page("b", [item("older", text="café")])
        if cursor == "next":
            return page("a", [item("tail", text="earlier", completedAtMs=5)], "again")
        prompt = item(
            "prompt", "userMessage", content=[{"type": "text", "text": "Cafe\u0301 世界"}], startedAtMs=100
        )
        result = page(
            "a",
            [
                item("cmd", "commandExecution", command="café"),
                item("reply", text="Café", startedAtMs=120),
                prompt,
                prompt,
            ],
            "next",
        )
        result["data"][1]["completedAtMs"] = 155
        return result


async def archive(root, binary, dist, port):
    async with (
        Search(root).listen() as host,
        profile(root, binary, dist, port) as (owner, password, url, state, _),
        login(url, state, password) as peer,
    ):
        target = success(await owner.post(ENROLL, json=host.enrollment(False)))
        base = f"targets/{target['targetId']}/threads/"
        path = base + host.archived
        search = path + "/history-search"
        clock = path + "/message-time"
        refused(await owner.get(clock), 404)
        refused(await owner.post(search, json={"query": "café"}), 404)
        check(not host.calls(ITEMS), "missing scope reached history")
        times = success(await owner.get(clock, params={"archived": True}))
        check((times["lastMessageAt"], times["lastInputAt"]) == (0.155, 0.1), "producer timestamps")
        query = dict(query=" CAFÉ ", archived=True)
        first = success(await owner.post(search, json=query))
        check([v["itemId"] for v in first["matches"]] == ["reply", "prompt"], "dedup and non-chat exclusion")
        check(
            first["matches"][1]["excerpt"] == "Café 世界" and first["matches"][0]["completedAtMs"] == 155,
            "normalized excerpt",
        )
        check(
            first["scanned"] == 5
            and first["nextCursor"]
            and [p["limit"] for p in host.calls(ITEMS)] == [4, 4, 16],
            "two native batches",
        )
        body = dict(query="CAFE\u0301", archived=True, cursor=first["nextCursor"])
        refused(await owner.post(base + SAVED + "/history-search", json=body | {"archived": False}), 409)
        refused(await owner.post(search, json=body | {"query": "   "}), 409)
        refused(await owner.post(search, json=body | {"query": "x" * 301}), 422)
        last = success(await peer.post(search, json=body))
        check(
            last["scanned"] == 1 and last["matches"][0]["itemId"] == "older" and not last["nextCursor"],
            "owner continuation",
        )
        check(
            len(host.calls(ITEMS)) == 4
            and not host.responses
            and not host.unexpected
            and not host.calls(TURNS)
            and not host.calls("thread/resume")
            and not host.calls("turn/start"),
            "no implicit page or attachment",
        )


if __name__ == "__main__":
    main(__doc__, dict(archive=archive))
