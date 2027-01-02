"""Check each interaction_keys case only on its own inputs and postconditions."""

SITES = {
    "decisions-options": {
        51: ("screen(t, inline)", "observe(p)"),
        60: ("options.press('Enter')", "group(p,'empty')"),
        62: ("emitted(p)", "group(p,'space')"),
        66: ("aria-pressed", "moved(p,'up')"),
        68: ("active(first)", "moved(p,'wrapDown')"),
        70: ("active(last)", "moved(p,'wrapUp')"),
        74: ("↵", "candidate(p)"),
        80: ("active(first)", "moved(p,'down')"),
        83: ("active(last)", "moved(p,'tab')"),
        85: ("active(first)", "moved(p,'back')"),
        89: ("first.focus()", "moved(p,'focus')"),
        101: ("emitted(p)", "guards(p,ignored)"),
        110: (")", "decision(p)"),
        113: ("choice: 'accept'", "group(p,'selected')"),
        128: ("scrollTop = 0", "clippedBefore(p,target)"),
        132: ("emitted(p)", "revealed(p,target)"),
        134: ("候选21", "confirmed(p,21)"),
        139: ("scrollTop = 10000", "clippedBefore(p,first)"),
        141: ("emitted(p)", "revealed(p,first)"),
        143: ("候选0", "confirmed(p,0)"),
        248: ("emitted(p)", "answered(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(321, 340)]}
