"""Read prepared execution records, without requesting any operation or starting a process."""

from rust_fixture import ACTIVE, TURN
from single_target import run_single
from transcript_pair import ReaderTarget

OUTPUT = "line\n" * 6000 + "final line"


class ActivityTarget(ReaderTarget):
    require_activity = False

    def __init__(self, home):
        super().__init__(home)
        self.running = False
        self.record = {
            "id": "observation",
            "type": "commandExecution",
            "command": "synthetic activity",
            "status": "completed",
            "exitCode": 0,
            "durationMs": 2500,
        }

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            result = await super().rpc(ws, method, params)
            assert params["turnId"] == TURN and params["sortDirection"] == "desc"
            item = (
                {**self.record, "outputDeferred": True}
                if params.get("deferOutput")
                else {**self.record, "aggregatedOutput": OUTPUT}
            )
            result["data"].append({"turnId": TURN, "item": item})
            return result
        if method == "thread/items/read":
            item = {**self.record, "aggregatedOutput": OUTPUT}
            return {"data": [{"turnId": TURN, "item": item}]}
        return await super().rpc(ws, method, params)

    def expected_reads(self, mode):
        return ["observation", "observation"] if self.require_activity or mode == "python" else []

    def verify(self, mode):
        super().verify(mode)
        detail = [
            p for p in self.calls("thread/items/list") if p["threadId"] == ACTIVE and not p.get("deferOutput")
        ]
        assert len(detail) == (1 if self.require_activity or mode == "python" else 0)


if __name__ == "__main__":
    run_single(ActivityTarget, "activity_pair.mjs", __doc__)
