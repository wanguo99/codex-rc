"""Check each interaction_expand case only on its own inputs and postconditions."""

SITES = {
    "decisions-approval": {
        362: ("results.other", "expand(t,component,kinds)"),
    },
    "decisions-entry": {
        205: ("emitted(p)", "collapse(p,approval,how,tick)"),
    },
    "proof-late-inline": {
        65: ("window.toggles", "opened(p,observed)"),
        87: ("window.scrollY", "resized(p,observed,top)"),
        104: ("window.followers", "unloaded(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [274, 275, *range(286, 295), *range(315, 321)]}
