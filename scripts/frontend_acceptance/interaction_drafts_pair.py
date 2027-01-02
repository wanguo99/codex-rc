"""Switch the real presentation preference or retire a synthetic unanswered question.

Run --case switch|retire|projection. The fixture does not accept any native response.
"""

from interaction_pair import InteractionTarget, revised
from rust_fixture import TURN
from task_fixture_pair import run_cases


class InteractionDrafts(InteractionTarget):
    def __init__(self, home, variant):
        super().__init__(home)
        self.steps_wanted = ("remove", "draft", "end")
        if variant == "projection":
            self.steps_wanted = ("remove", "draft", "retire", "again", "end")
        elif variant == "retire":
            self.steps_wanted = ("remove", "draft", "partial", "refresh", "retire", "again", "end")

    async def stage(self, action):
        assert self.steps_wanted[len(self.steps)] == action and not self.responses
        self.steps.append(action)
        if action in {"remove", "retire", "end"}:
            assert self.pending["id"] == (42 if action == "remove" else "draft")
            await self.resolve()
        elif action in {"draft", "again"}:
            assert self.pending is None
            self.pending = revised("Draft note?", "draft")
            self.pending["params"]["questions"][0].update(isOther=True, options=[])
            await self.broadcast(self.pending)
        else:
            assert self.pending["id"] == "draft"
            await self.emit(
                "item/completed",
                turnId=TURN,
                item={"type": "agentMessage", "id": "marker-" + action, "text": "Synthetic marker."},
            )

    def verify(self, _mode):
        self.verify_exchange(self.steps_wanted, [])


if __name__ == "__main__":
    run_cases(InteractionDrafts, "interaction_drafts_pair.mjs", __doc__, ("switch", "retire", "projection"))
