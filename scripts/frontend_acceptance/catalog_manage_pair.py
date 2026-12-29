"""Explicit menu rename, archive search and restore on temporary synthetic history."""

from list_preferences_pair import ARCHIVED, PreferencesTarget
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single
from task_fixture_pair import READS


class MenuTarget(PreferencesTarget):
    def __init__(self, root):
        super().__init__(root)
        self.renamed = False

    def meta(self, thread):
        row = super().meta(thread)
        if thread == SAVED and self.renamed:
            row["name"] = "renamed sample"
        return row

    async def rpc(self, ws, method, params):
        if method == "model/list":
            return {"data": [{"model": "synthetic", "displayName": "Fixture choice"}]}
        if method == "thread/name/set":
            assert params == {"threadId": SAVED, "name": "renamed sample"}
            assert not self.renamed
            self.renamed = True
            return {}
        if method == "thread/unarchive":
            assert params == {"threadId": ARCHIVED}
            assert ARCHIVED not in self.saved
            self.saved.add(ARCHIVED)
            return {}
        if method == "thread/list" and params["archived"] and ARCHIVED in self.saved:
            return {"data": []}
        if method == "thread/turns/list" and params["threadId"] == SAVED:
            return {"data": [{"id": TURN, "status": "completed", "itemsView": "notLoaded", "items": []}]}
        if method == "thread/items/list" and params["threadId"] == SAVED:
            item = {"type": "agentMessage", "id": "cold", "text": "rename snapshot"}
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        current = mode == "python" or require_current
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.responses and not self.unexpected
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert self.loaded == {ACTIVE} and self.saved == (
            {ACTIVE, SAVED, ARCHIVED} if current else {ACTIVE, SAVED}
        )
        assert self.renamed == current
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert (
            not {f.get("method") for f in self.frames}
            - READS
            - {
                "thread/unarchive",
                "thread/name/set",
                "thread/unsubscribe",
                "model/list",
            }
        )
        assert self.calls("model/list") == ([{"includeHidden": False, "limit": 100}] if current else [])
        assert self.calls("thread/unarchive") == ([{"threadId": ARCHIVED}] if current else [])
        assert self.calls("thread/name/set") == (
            [{"threadId": SAVED, "name": "renamed sample"}] if current else []
        )


if __name__ == "__main__":
    run_single(MenuTarget, "catalog_manage_pair.mjs", __doc__)
