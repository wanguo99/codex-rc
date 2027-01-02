"""Real E05 projection of synthetic mode, activity metadata and chat text."""

from epoch_locator_pair import ControlledReader, run_reader
from plan_modes_pair import EFFORT, MODEL, native
from rust_fixture import TURN


class LiveFacets(ControlledReader):
    expected = ("mode", "activity", "text", "after")

    def meta(self, thread):
        return {**super().meta(thread), "modelProvider": "fixture", "model": MODEL, "reasoningEffort": EFFORT}

    async def step(self, name):
        if name == "mode":
            await self.emit(
                "thread/settings/updated",
                threadSettings={"model": MODEL, "effort": EFFORT, "collaborationMode": native("plan")},
            )
        elif name == "activity":
            # In-memory metadata only. There is no file or filesystem operation.
            item = {
                "id": "observation",
                "type": "fileChange",
                "status": "completed",
                "changes": [{"path": "synthetic-fragment", "kind": {"type": "update"}, "diff": "+fixture"}],
            }
            await self.emit("item/completed", turnId=TURN, item=item)
        elif name == "text":
            await self.append(" live")
        else:
            assert name == "after"
            await self.append(" off")

    def verify(self, mode):
        super().verify(mode)
        assert not self.calls("thread/settings/update")
        assert self.text == "alpha paired message live off" and not self.unexpected


if __name__ == "__main__":
    run_reader(LiveFacets, "live_facets_pair.mjs")
