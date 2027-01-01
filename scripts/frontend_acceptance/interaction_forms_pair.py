"""Two devices, negative-only synthetic decisions and atomic multi-question responses.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/interaction_forms_pair.py
Optionally add --narrow and/or --rust-binary PATH (same frontend/dist).
"""

from interaction_pair import InteractionTarget
from rust_fixture import approval, question
from single_target import run_single

# Each input method receives a distinct native ID. The revision never has a
# corresponding expected response; the fixture explicitly cancels it instead.
REJECTIONS = range(42, 47)
BATCHES = ("editor", "pointer", "enter", "space")
STEPS = (
    *(f"declined-{i}" for i in REJECTIONS),
    *(step for name in BATCHES for step in (name, f"answered-{name}")),
    "masked",
    "cancel-masked",
    "original",
    "revision",
    "cancel",
    "final",
)
EXPECTED = [
    *({"id": i, "result": {"decision": "decline"}} for i in REJECTIONS),
    *(
        {
            "id": name,
            "result": {
                "answers": {
                    "value": {"answers": ["Second"]},
                    "note": {"answers": [f"  {name} reply  "]},
                }
            },
        }
        for name in BATCHES
    ),
]


def rejection(i):
    request = approval()
    request["id"] = i
    request["params"].update(command="synthetic approval label", itemId=f"decision-{i}")
    return request


def form(name, revised=False):
    request = question()
    request["id"] = name
    params = request["params"]
    params["itemId"] = name
    choice = params["questions"][0]
    note = dict(choice, id="note", header="Note", question="Add a note?", isOther=True)
    if name == "masked":
        masked = dict(note, id="masked", header="Masked", question="Masked?", isSecret=True, options=[])
        params["questions"] = [masked, note]
    elif name == "version":
        extra = dict(
            note, id="extra", header="Extra", question="Updated?" if revised else "Original?", options=[]
        )
        last = dict(note, id="last", header="Last", question="Last?")
        params["questions"] = [note, extra, last]
    else:
        params["questions"].append(note)
    return request


class FormTarget(InteractionTarget):
    def __init__(self, home):
        super().__init__(home)
        self.pending = rejection(REJECTIONS.start)

    async def stage(self, action):
        assert action == STEPS[len(self.steps)]
        self.steps.append(action)
        delivered = sum(s.startswith(("declined-", "answered-")) for s in self.steps)
        assert self.responses == EXPECTED[:delivered]
        if action in {"cancel", "cancel-masked"}:
            expected = form("masked") if action == "cancel-masked" else form("version", True)
            assert self.pending == expected
            await self.resolve()
            return
        if action == "revision":
            assert self.pending == form("version")
            self.pending = form("version", True)
        else:
            assert self.pending is None
            if action.startswith("declined-") and delivered < len(REJECTIONS):
                self.pending = rejection(REJECTIONS[delivered])
            elif action in BATCHES or action == "masked":
                self.pending = form(action)
            elif action == "original":
                self.pending = form("version")
            else:
                return
        assert self.clients
        await self.broadcast(self.pending)

    def verify(self, mode):
        self.verify_exchange(STEPS, EXPECTED)


if __name__ == "__main__":
    run_single(FormTarget, "interaction_forms_pair.mjs", __doc__)
