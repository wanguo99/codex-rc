"""FE11 isolated native plan events for Python d2da14d9 and Rust ff327502."""

from plan_stages_pair import StageTarget, STATES
from single_target import run_single


class PlanUpdates(StageTarget):
    sequence = ("earlier", "next", "current", "repeat", "hundred", "oneMore", "fiveHundred", "long", "empty")

    async def advance(self, step):
        if step in {"earlier", "next", "current"}:
            return await super().advance(step)
        sizes = {"hundred": 100, "oneMore": 101, "fiveHundred": 500}
        if step == "repeat":
            rows = [{"step": f"current phase {i}", "status": status} for i, status in enumerate(STATES, 1)]
        elif step in sizes:
            count = sizes[step]
            rows = [
                {"step": f"{step} {i}", "status": "completed" if i < count else "inProgress"}
                for i in range(1, count + 1)
            ]
        elif step == "long":
            rows = [{"step": "长" * 4096, "status": "inProgress"}]
        else:
            assert step == "empty"
            rows = []
        await self.emit("turn/plan/updated", turnId=self.turn, plan=rows)
        self.text += " " + step
        await self.emit("item/agentMessage/delta", turnId=self.turn, itemId="answer", delta=" " + step)


if __name__ == "__main__":
    run_single(PlanUpdates, "fe11_plan_pair.mjs", __doc__)
