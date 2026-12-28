"""Read a saved synthetic session with multiple execution summaries. No operation, resume or command is sent to it."""

from collections import Counter
from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

TURNS = ("newest", "middle", "oldest")


class HistoryTarget(Target):
    require_activity = False

    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.attempts = Counter()

    @staticmethod
    def record(turn, index):
        label = f"{turn} record {index:02d}"
        item = {
            "type": "commandExecution",
            "id": f"{turn}-{index}",
            "command": label,
            "status": "completed",
            "exitCode": 0,
            "durationMs": 1200,
            "aggregatedOutput": f"Result {index:02d}",
        }
        return {"turnId": turn, "item": item}

    def activity(self, turn, params):
        # The API will sign this native cursor for the specific session and turn.
        start = int(params.get("cursor") or 0)
        self.attempts[(turn, start)] += 1
        if turn != "oldest" and start == 0 and self.attempts[(turn, start)] == 1:
            # Return one item from another turn. A scoped read must reject the whole page.
            return {"data": [self.record("wrong-turn", 0)]}
        if start == 30 and self.attempts[turn, 30] == 1:
            # A stationary native cursor must fail at the service boundary.
            return {"data": [self.record(turn, 30)], "nextCursor": "30"}
        if start >= 60 and self.attempts[turn, 60] == 1:
            # Real signed cursors A → B → A. Each raw page advances; the UI
            # must still reject a cycle over earlier public pages.
            end = min(90, start + params["limit"])
            rows = [self.record(turn, 150 - index) for index in range(start, end)]
            return {"data": rows, "nextCursor": str(end) if end < 90 else "30"}
        total = 1 if turn == "oldest" else 61
        end = min(total, start + params["limit"])
        rows = [self.record(turn, total - index - 1) for index in range(start, end)]
        return {"data": rows, "nextCursor": str(end) if end < total else None}

    async def rpc(self, ws, method, params):
        if params.get("threadId") == SAVED:
            if method == "thread/turns/list":
                if "cursor" not in params:
                    return {"data": []}
                index = int(params["cursor"] or 0)
                row = {"id": TURNS[index], "status": "completed", "itemsView": "notLoaded", "items": []}
                return {"data": [row], "nextCursor": str(index + 1) if index + 1 < len(TURNS) else None}
            if method == "thread/items/list":
                if not params.get("turnId"):
                    return {"data": []}
                turn = params["turnId"]
                if not params.get("deferOutput"):
                    return self.activity(turn, params)
                text = "\n\n".join([f"Message {turn}"] + [f"Line {n}" for n in range(19)])
                message = {"type": "agentMessage", "id": "answer-" + turn, "text": text}
                record = self.record(turn, 0 if turn == "oldest" else 60)
                record["item"].pop("aggregatedOutput")
                record["outputDeferred"] = True
                return {"data": [{"turnId": turn, "item": message}, record]}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
        assert not {j.get("method") for j in self.frames} - {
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
        reads = [p for p in self.calls("thread/items/list") if p["threadId"] == SAVED and p.get("turnId")]
        assert all(
            p["deferImages"]
            and p["sortDirection"] == "desc"
            and p["turnId"] in TURNS
            and 0 < p["limit"] <= 16
            for p in reads
        )
        assert {p["turnId"] for p in reads if p.get("deferOutput")} == set(TURNS)
        if mode == "rust" and not self.require_activity:
            assert not self.attempts
        else:
            for turn in ("newest", "middle"):
                assert self.attempts[turn, 0] >= 2
                assert self.attempts[turn, 30] == 2 and self.attempts[turn, 60] == 2
            assert self.attempts["oldest", 0]


if __name__ == "__main__":
    run_single(HistoryTarget, "activity_history_pair.mjs", __doc__)
