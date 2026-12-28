"""Read-only child rows, ordered failure text and revoked synthetic lineage."""

from uuid import uuid4
from rust_fixture import ACTIVE, SAVED, metadata
from single_target import run_single
from task_fixture_pair import TaskTarget

LABELS = ("活动", "空闲", "未标注", "未识别", "历史")
STATUSES = ("active", "idle", "idle", "idle", "notLoaded")
CHILDREN = [str(uuid4()) for _ in LABELS]


class Family(TaskTarget):
    require_children = False

    def turns(self, child):
        return [p for p in self.calls("thread/turns/list") if p["threadId"] == child]

    async def rpc(self, ws, method, params):
        if method == "thread/list" and "ancestorThreadId" in params:
            rows = []
            for index, child in enumerate(CHILDREN):
                # After the second selection remove the active child's
                # parent relationship. Next page must be refused before RPC.
                revoked = index == 0 and len(self.turns(child)) >= 6
                source = {
                    "subAgent": {
                        "thread_spawn": {"parent_thread_id": SAVED if revoked else ACTIVE, "depth": 1}
                    }
                }
                rows.append(
                    {
                        **metadata(child),
                        "agentNickname": "合成" + LABELS[index],
                        "status": {"type": STATUSES[index]},
                        "source": source,
                    }
                )
            return {"data": rows}
        child = params.get("threadId")
        if child in CHILDREN:
            index = CHILDREN.index(child)
            if method == "thread/turns/list":
                early = bool(params.get("cursor"))
                turn = {
                    "id": "history" if early else "latest",
                    "status": "completed" if early else "failed",
                    "itemsView": "notLoaded",
                    "items": [],
                }
                if not early:
                    turn["error"] = {"message": "合成子任务中止"}
                return {"data": [turn], "nextCursor": "previous" if not early and index == 0 else None}
            if method == "thread/items/list":
                turn = params["turnId"]
                answer = "合成旧回复" if turn == "history" else "合成回复"
                if index == 4:
                    answer += "字" * 30000
                return {
                    "data": [
                        {"turnId": turn, "item": {"type": "agentMessage", "id": "answer", "text": answer}},
                        {
                            "turnId": turn,
                            "item": {
                                "type": "userMessage",
                                "id": "prompt",
                                "content": [{"type": "text", "text": "合成问题\n**保留格式**"}],
                            },
                        },
                    ]
                }
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        self.verify_scope(backend)
        branches = [p for p in self.calls("thread/list") if "ancestorThreadId" in p]
        if backend == "rust" and not self.require_children:
            assert not branches and all(not self.turns(ch) for ch in CHILDREN)
            return
        assert len(branches) == 14
        for p in branches:
            assert p["ancestorThreadId"] == ACTIVE and p["currentAccountOnly"] is True
            assert p["archived"] is False and p["limit"] == 100 and "subAgentThreadSpawn" in p["sourceKinds"]
        for i, child in enumerate(CHILDREN):
            calls = [f for f in self.frames if f.get("params", {}).get("threadId") == child]
            cursors = [None, "previous", "previous", None, "previous", None] if i == 0 else [None]
            assert [f["method"] for f in calls] == ["thread/turns/list", "thread/items/list"] * len(cursors)
            assert [p.get("cursor") for p in self.turns(child)] == cursors
            for j, cursor in enumerate(cursors):
                parent = calls[2 * j]["params"]
                child_page = calls[2 * j + 1]["params"]
                assert (
                    parent["sortDirection"] == "desc"
                    and parent["limit"] == 1
                    and parent["itemsView"] == "notLoaded"
                )
                assert child_page["turnId"] == ("history" if cursor else "latest")
                assert child_page["sortDirection"] == "desc" and child_page.get("cursor") is None


if __name__ == "__main__":
    run_single(Family, "child_history_pair.mjs", __doc__)
