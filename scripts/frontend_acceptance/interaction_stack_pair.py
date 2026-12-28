"""Exercise two devices on a stack of synthetic questions. No native response is permitted."""

from interaction_pair import InteractionTarget
from rust_fixture import approval, question
from single_target import run_single

STEPS = ("ready", "stack", "cancel", "batch", "retire", "inline", "done", "cards", "final")


def questions(name, size):
    packet = question()
    packet["id"] = name
    values = []
    for index in range(size):
        stem = f"Prompt {index + 1}"
        text = stem + ("    " + "測" * 300 if size == 4 and index < 2 else "?")
        row = dict(packet["params"]["questions"][0], id=f"q{index}", header=stem, question=text)
        if size == 4 and index == 1:
            row.update(isOther=True, options=[])
        values.append(row)
    packet["params"].update(itemId=name, questions=values)
    return packet


class StackTarget(InteractionTarget):
    async def stage(self, action):
        assert action == STEPS[len(self.steps)]
        assert self.clients and not self.responses
        self.steps.append(action)
        if action in {"ready", "cancel", "retire", "done", "final"}:
            expected = 42 if action == "ready" else self.steps[-2]
            assert self.pending["id"] == expected
            await self.resolve()
            return
        assert self.pending is None
        if action == "inline":
            self.pending = approval()
            self.pending["id"] = action
            self.pending["params"].update(itemId=action, command="inline synthetic label")
        else:
            self.pending = questions(action, 4 if action == "stack" else 2)
        await self.broadcast(self.pending)

    def verify(self, mode):
        self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_single(StackTarget, "interaction_stack_pair.mjs", __doc__)
