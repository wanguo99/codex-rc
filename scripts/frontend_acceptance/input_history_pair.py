"""Read independent input history through a real scoped transcript cursor.

Repeat with --case pages|ten|empty|cursor and the usual single-target browser flags.
"""

from rust_fixture import ACTIVE, TURN
from task_fixture_pair import run_cases
from transcript_pair import ReaderTarget

CASES = ("pages", "ten", "empty", "cursor")


class Inputs(ReaderTarget):
    preview = False

    def __init__(self, home, case):
        super().__init__(home)
        self.case = case
        self.running = False

    async def rpc(self, ws, method, params):
        if params.get("threadId") == ACTIVE:
            if method == "thread/turns/list" and "cursor" in params:
                index = int(params.get("cursor") or 0)
                assert 0 <= index <= 12
                turn = f"past-{index}" if index else TURN
                return {
                    "data": [{"id": turn, "status": "completed", "itemsView": "notLoaded", "items": []}],
                    "nextCursor": str(index + 1) if index < (3 if self.case == "empty" else 12) else None,
                }
            if method == "thread/items/list" and params.get("turnId"):
                turn = params["turnId"]
                if turn == TURN:
                    text = "Current synthetic page\n\n" + ("Preserve this position.\n\n" * 45)
                    rows = [{"id": "answer", "type": "agentMessage", "text": text}]
                else:
                    n = int(turn.removeprefix("past-"))
                    if self.case == "empty" or n < 3:
                        rows = [{"id": f"no-entry-{n}", "type": "agentMessage", "text": f"Older reply {n}."}]
                    else:
                        # Repeat each text to exercise deduplication before applying the cap.
                        numbers = list(range(11)) if self.case == "ten" and n == 3 else [n]
                        rows = [
                            {
                                "id": f"input-{n}-{i}-{j}",
                                "type": "userMessage",
                                "content": [{"type": "text", "text": f"Recall {n}-{i}"}],
                            }
                            for i in numbers
                            for j in range(2 if i == numbers[0] else 1)
                        ]
                offset = int(params.get("cursor") or 0)
                end = offset + params["limit"]
                return {
                    "data": [{"turnId": turn, "item": item} for item in rows[offset:end]],
                    "nextCursor": str(end) if end < len(rows) else None,
                }
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        super().verify(mode)
        old = [
            x["turnId"] for x in self.calls("thread/items/list") if x.get("turnId", "").startswith("past-")
        ]
        assert old and all(
            x["threadId"] == ACTIVE for x in self.calls("thread/turns/list") if x.get("cursor")
        )
        normal = list(dict.fromkeys(old))
        upper = {
            "pages": 10 if mode == "python" else 4,
            "ten": 4 if mode == "python" else 3,
            "empty": 3,
            "cursor": 4 if mode == "python" else 1,
        }[self.case]
        assert normal == [f"past-{n}" for n in range(1, upper + 1)]
        assert not self.unexpected


if __name__ == "__main__":
    run_cases(Inputs, "input_history_pair.mjs", __doc__, CASES)
