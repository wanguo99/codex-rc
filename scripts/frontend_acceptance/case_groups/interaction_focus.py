"""Check each interaction_focus case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        349: ("#origin", "enter(p)"),
        358: ("origin.focus()", "start(p)"),
        363: ("items[pos + 1]", "moved(p,pos,how)"),
        368: ("请回答A", "restored(p)"),
        372: ("answers(p)", "returned(p)"),
        544: ("请回答alpha", "bundled(p,windowWrites)"),
        549: ("red-dot.big", "desktop(p,sessionRow,windowWrites)"),
    },
    "decisions-entry": {
        222: ("windowWrites", "handheld(p,before,windowWrites)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(555, 565), 571, 572]}
