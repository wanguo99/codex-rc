"""Remote-only mode hints from a fixed synthetic peer. The browser stays read-only."""

from plan_modes_pair import ModeTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single


class SyncTarget(ModeTarget):
    sequence = ("default", "plan", "plan", "default", "stale", "new", "hidden", "reconnect")

    async def advance(self, step):
        await self.announce(
            {"stale": "plan", "new": "default", "hidden": "plan", "reconnect": "default"}.get(step, step)
        )

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "thread/items/list" and params["threadId"] == ACTIVE:
            result["data"].insert(
                0,
                {
                    "turnId": TURN,
                    "item": {
                        "type": "agentMessage",
                        "id": "scroll",
                        "text": "\n\n".join(f"Synthetic reading line {i}" for i in range(75)),
                    },
                },
            )
        return result

    def verify(self, mode):
        self.verify_reads()
        assert self.loaded == {ACTIVE} and self.mode == "default"
        assert not self.calls("thread/goal/get")


if __name__ == "__main__":
    run_single(SyncTarget, "plan_sync_pair.mjs", __doc__)
