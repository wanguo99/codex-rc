"""Check individual members of one synthetic batch, without any second mutation."""

from receipt_batch_pair import Batch
from rust_fixture import TURN
from single_target import run_single


class Members(Batch):
    async def rpc(self, ws, method, params):
        if method == "thread/turns/list" and params["threadId"] in self.archived:
            return {"data": [{"id": TURN, "status": "completed", "itemsView": "notLoaded", "items": []}]}
        if method == "thread/items/list" and params["threadId"] in self.archived:
            item = {
                "type": "agentMessage",
                "id": "sample",
                "text": "entry " + self.labels[params["threadId"]],
            }
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        super().verify(mode)
        # The catalog may also read four timestamps for every saved row.
        # Only turn-scoped reads prove an explicitly opened transcript.
        inspected = {
            q["threadId"]
            for q in self.calls("thread/items/list")
            if q["threadId"] in self.labels and q.get("turnId") == TURN
        }
        assert len(inspected) == (3 if mode == "python" else 0)


if __name__ == "__main__":
    run_single(Members, "receipt_member_pair.mjs", __doc__)
