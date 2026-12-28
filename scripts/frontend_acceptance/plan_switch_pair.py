"""Two loaded, synthetic native threads. Only the second may switch its mode once."""

from plan_fixture import READS
from plan_modes_pair import ModeTarget, MODEL, EFFORT, native
from rust_fixture import ACTIVE, SAVED
from single_target import run_single


class SwitchTarget(ModeTarget):
    sequence = ("first", "hold", "second", "reset")

    def __init__(self, home):
        super().__init__(home)
        self.loaded.add(SAVED)
        self.second = None

    async def peer(self, mode):
        self.second = mode
        await self.emit(
            "thread/settings/updated",
            threadId=SAVED,
            threadSettings={"model": MODEL, "effort": EFFORT, "collaborationMode": native(mode)},
        )

    async def advance(self, step):
        if step == "second":
            await self.peer("default")
        else:
            await self.announce("plan" if step == "hold" else "default")

    async def rpc(self, ws, method, params):
        if method == "thread/settings/update":
            if (
                params == {"threadId": SAVED, "collaborationMode": native("plan")}
                and self.second == "default"
            ):
                await self.peer("plan")
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == self.saved == {ACTIVE, SAVED}
        assert tuple(self.observed) == self.sequence
        assert all(q["threadId"] in self.loaded for q in self.calls("thread/resume"))
        assert all(q["threadId"] == SAVED for q in self.calls("thread/goal/get"))
        assert all(q["currentAccountOnly"] and not q["archived"] for q in self.calls("thread/list"))
        assert not self.responses and not self.unexpected
        assert {f.get("method") for f in self.frames} <= READS | {"thread/settings/update"}
        assert self.calls("thread/settings/update") == (
            [{"threadId": SAVED, "collaborationMode": native("plan")}] if mode == "python" else []
        )
        assert self.second == ("plan" if mode == "python" else "default") and self.mode == "default"


if __name__ == "__main__":
    run_single(SwitchTarget, "plan_switch_pair.mjs", __doc__)
