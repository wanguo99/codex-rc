SITES = {
    "sync": {
        195: ("rig(t)", "traceVisibility(p)"),
        245: ("seen.notices", "visibility(p,seen)"),
        249: ("rig(t)", "traceSockets(p)"),
        308: (")", "old(p,seen)"),
        312: ("rig(t)", "select(p)"),
        339: (")", "replacement(p,results)"),
    }
}

CASES = {
    *(f"W22-{n:03}" for n in [*range(15, 32), *range(33, 39)]),
}
