"""Exercise Plan switches and one genuine active-goal refusal on a synthetic thread."""

from rust_fixture import ACTIVE
from single_target import run_single
from task_fixture_pair import THREAD, TaskTarget


class Modes(TaskTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/goal/get":
            live = len(self.calls(method)) == 1
            self.goal = {
                "threadId": ACTIVE,
                "status": "active" if live else "paused",
                "objective": "合成阻塞目标",
                "updatedAt": 1 if live else 2,
            }
        if method == "thread/settings/update":
            self.mode = "plan" if self.mode == "default" else "default"
            await self.emit(
                "thread/settings/updated",
                threadSettings={"model": "fixture", "effort": "high", "collaborationMode": self.settings()},
            )
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, backend):
        if backend == "rust":
            self.verify_scope(backend)
            return
        changed = self.calls("thread/settings/update")
        assert len(changed) in (4, 6) and self.mode == "default"
        assert len(self.calls("thread/goal/get")) == len(changed) + 1
        assert self.calls("collaborationMode/list") == [{}]
        expected = []
        for item in range(len(changed)):
            settings = {**self.settings(), "mode": "default" if item % 2 else "plan"}
            expected.append(("thread/settings/update", {**THREAD, "collaborationMode": settings}))
        self.verify_scope(backend, expected)


if __name__ == "__main__":
    run_single(Modes, "task_modes_pair.mjs", __doc__)
