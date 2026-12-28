SITES = {
    "planning-stages": {
        43: ("动手", "active(p,rows)"),
        46: ("尚未收到", "gap(p)"),
        50: ("button", "replacement(p,openPlan,plan,prior,attached,patch)"),
        84: ("defaultOpen", "start(label,target)"),
        89: ("defaultOpen", "toggle(label,key,target,!defaultOpen)"),
        92: ("defaultOpen", "toggle(label,key,target,defaultOpen)"),
    }
}

CASES = {
    *(f"W19-{n:03}" for n in [*range(108, 115), *range(117, 134), 787, 788]),
}
