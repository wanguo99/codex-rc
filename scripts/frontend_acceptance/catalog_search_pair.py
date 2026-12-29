"""Separate real directory and title cursors, cold and archived history search, one test account."""

from uuid import uuid4

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single

ALIAS, INDEX, LATER, THIRD, ARCHIVED = (str(uuid4()) for _ in range(5))
NAMES = {ALIAS: "alias", INDEX: "indexed", LATER: "later", THIRD: "third", ARCHIVED: "archived"}


class SearchTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.saved.update({ALIAS, INDEX, LATER, THIRD})
        self.list_second, self.list_third, self.title_second = (str(uuid4()) for _ in range(3))
        self.next = {tid: str(uuid4()) for tid in [SAVED, ARCHIVED]}

    def meta(self, thread):
        data = super().meta(thread)
        if thread in NAMES:
            data["name"] = "alpha " + NAMES[thread]
        return data

    def page(self, params):
        cursor = params.get("cursor")
        term = params.get("searchTerm", "")
        if params.get("archived"):
            return [ARCHIVED] if term in {"", "archived"} else [], None
        # Index-only match whose displayed title no longer contains the term.
        if term == "indexed":
            return ([INDEX], None) if cursor == self.title_second else ([ALIAS], self.title_second)
        if term == "history":
            return [SAVED, ALIAS], None
        if term:
            return [], None
        if cursor == self.list_third:
            return [THIRD], None
        if cursor == self.list_second:
            return [SAVED, LATER], self.list_third
        return [ACTIVE, SAVED], self.list_second

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            if "includedThreadIds" in params:
                allowed = {ARCHIVED} if params["archived"] else self.saved
                ids = [key for key in params["includedThreadIds"] if key in allowed]
                cursor = None
            else:
                ids, cursor = self.page(params)
            return {"data": [self.meta(key) for key in ids], "nextCursor": cursor}
        if method == "thread/items/list":
            tid = params["threadId"]
            if "cursor" in params and "turnId" not in params:
                advance = tid in self.next and not params["cursor"]
                if advance:
                    text = "x" * 100_001
                else:
                    text = "quartz frost " + ("current" if tid == ACTIVE else "second")
                item = {"type": "agentMessage", "id": "before" if advance else "hit", "text": text}
                return {
                    "data": [{"turnId": TURN, "item": item}],
                    "nextCursor": self.next[tid] if advance else None,
                }
            if tid != ACTIVE:
                return {"data": []}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED, ALIAS, INDEX, LATER, THIRD}
        assert all(call["threadId"] == ACTIVE for call in self.calls("thread/resume"))
        assert all(call["currentAccountOnly"] for call in self.calls("thread/list"))
        pages = [q for q in self.calls("thread/list") if "includedThreadIds" not in q]
        assert bool([q for q in pages if q["archived"]]) == (current)
        assert {self.list_second, self.list_third, self.title_second} <= {q.get("cursor") for q in pages}
        assert all(
            q.get("searchTerm", "") == ("indexed" if q["cursor"] == self.title_second else "")
            for q in pages
            if q.get("cursor")
        )
        searches = [q for q in self.calls("thread/items/list") if "cursor" in q and "turnId" not in q]
        if current:
            assert len(searches) == 5
            assert {q["threadId"] for q in searches} == {ACTIVE, SAVED, ARCHIVED}
            assert all(
                any(q["threadId"] == key and q["cursor"] == token for q in searches)
                for key, token in self.next.items()
            )
        else:
            assert not searches
        assert not self.responses
        assert not {frame.get("method") for frame in self.frames} - {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
            "thread/unsubscribe",
        }


if __name__ == "__main__":
    run_single(SearchTarget, "catalog_search_pair.mjs", __doc__, active_catalog=True)
