"""Open and hide a question through the list, filtered results and the current chat."""

from interaction_pair import InteractionTarget
from rust_fixture import question
from single_target import run_single

STEPS = ("ready", "question", "cancel", "final")


class EntryTarget(InteractionTarget):
    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "thread/list" and params.get("searchTerm"):
            # The base fixture returns its whole directory, including nonmatches.
            query = params["searchTerm"].lower()
            result["data"] = [t for t in result["data"] if query in t["name"].lower()]
        return result

    async def stage(self, action):
        assert action == STEPS[len(self.steps)]
        assert self.clients and not self.responses
        self.steps.append(action)
        if action in ("ready", "cancel"):
            assert self.pending["id"] == (42 if action == "ready" else "request-question")
            await self.resolve()
        elif action == "question":
            assert self.pending is None
            self.pending = question()
            self.pending["params"]["questions"][0].update(isOther=True, options=[])
            await self.broadcast(self.pending)
        else:
            assert self.pending is None

    def verify(self, mode):
        self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_single(EntryTarget, "interaction_entry_pair.mjs", __doc__)
