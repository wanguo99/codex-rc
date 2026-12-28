"""Read synthetic stored output and differences through the actual history adapter. No command is executed."""

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single

OLDER = "recorded"
PLAN = "## Reading plan\n\n**One local observation**"


def command(ident, title, output):
    return {
        "id": ident,
        "type": "commandExecution",
        "status": "completed",
        "command": title,
        "exitCode": 0,
        "durationMs": 1800,
        "aggregatedOutput": output,
    }


def changes(ident):
    return {
        "type": "fileChange",
        "status": "completed",
        "id": ident,
        "changes": [
            {
                "path": f"folder/{ident}/{'note-' * 12}{number:03}.txt",
                "diff": f"+ {ident} {number:03} {'x' * 64}",
            }
            for number in range(430)
        ],
    }


class OutputTarget(Target):
    require_activity = False

    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.details = 0
        self.items = {
            TURN: [
                command("broken", "Unavailable observation", "partial " * 4000),
                command("result", "Recorded note " * 2300, "recorded " * 3500 + "done"),
                changes("latest"),
                {"id": "proposal", "type": "plan", "text": PLAN},
            ],
            OLDER: [
                {"id": "past", "type": "agentMessage", "text": "Earlier note"},
                command("sample", "Previous observation", "Earlier result"),
                command("extended", "Earlier note " * 2400, "observation " * 10000 + "end of segment"),
                changes("stored"),
            ],
        }

    async def rpc(self, ws, method, params):
        if method == "thread/items/list" and params["threadId"] == SAVED:
            return {"data": []}
        if params.get("threadId") == ACTIVE:
            if method == "thread/turns/list":
                older = bool(params.get("cursor"))
                row = {
                    "id": OLDER if older else TURN,
                    "status": "completed",
                    "itemsView": "notLoaded",
                    "items": [],
                }
                return {"data": [row], "nextCursor": None if older else "prior"}
            if method == "thread/items/list":
                turn = params["turnId"]
                if turn == TURN and params.get("deferOutput"):
                    # A previously published snapshot has one completed item.
                    # Later H109 pages can include newly available records.
                    previous = command("prior", "Earlier observation", "")
                    return {
                        "data": [
                            {"turnId": turn, "item": self.items[turn][-1]},
                            {"turnId": turn, "item": previous},
                        ]
                    }
                if turn == TURN and not params.get("deferOutput"):
                    self.details += 1
                    if self.details != 2:
                        return {"data": [{"turnId": OLDER, "item": self.items[OLDER][1]}]}
                records = []
                for item in reversed(self.items[turn]):
                    entry = {"turnId": turn, "item": dict(item)}
                    if params.get("deferOutput") and item["type"] == "commandExecution":
                        entry["item"].pop("aggregatedOutput")
                        entry["outputDeferred"] = True
                        entry["item"]["outputDeferred"] = True
                    records.append(entry)
                return {"data": records}
            if method == "thread/items/read":
                turn = params["turnId"]
                (ident,) = params["itemIds"]
                n = self.calls(method).count(params)
                if ident == "broken" or (ident == "extended" and n == 5):
                    return {"data": []}
                item = next(i for i in self.items[turn] if i["id"] == ident)
                return {"data": [{"turnId": turn, "item": item}]}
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
            "thread/items/read",
            "thread/unsubscribe",
        }
        reads = [p for p in self.calls("thread/items/list") if p.get("threadId") == ACTIVE]
        assert all(
            p["turnId"] in self.items
            and p["limit"] >= 4
            and p["sortDirection"] == "desc"
            and p["deferImages"]
            for p in reads
        )
        assert {p["turnId"] for p in reads} == {TURN, OLDER}
        assert all(
            p["threadId"] == ACTIVE and p["turnId"] in self.items and len(p["itemIds"]) == 1
            for p in self.calls("thread/items/read")
        )
        if mode == "python" or self.require_activity:
            assert self.details == 3
            assert [p["turnId"] for p in reads if not p.get("deferOutput")] == [OLDER, TURN, TURN, TURN]
            expected = ["extended"] * 6 + ["stored"] * 2 + ["extended"] * 6 + ["stored"] * 2
            live = ["broken", "result", "result", "latest", "latest", "result", "result", "latest", "latest"]
            assert self.calls("thread/items/read") == [
                {"threadId": ACTIVE, "turnId": turn, "itemIds": [key]}
                for turn, keys in [(OLDER, expected), (TURN, live)]
                for key in keys
            ]
        if mode == "rust" and not self.require_activity:
            assert not self.calls("thread/items/read") and all(p.get("deferOutput") for p in reads)


if __name__ == "__main__":
    run_single(OutputTarget, "activity_outputs_pair.mjs", __doc__)
