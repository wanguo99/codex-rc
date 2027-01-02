SITES = {
    "planning-stages": {
        64: ("undefined", "stale(p,emitted)"),
        69: ("count", "pending(p)"),
        73: ("proposal", "valid(p,proposal,patch,emitted)"),
        84: ("defaultOpen", "initial(p,label,target)"),
        89: ("defaultOpen", "toggle(p,label,key,target,!defaultOpen)"),
        92: ("defaultOpen", "toggle(p,label,key,target,defaultOpen)"),
        123: ("})", "sample(p)"),
        126: ("已复制", "copied(p,emitted)"),
        171: ("active", "manual(goal,sections,commandWrites,settingsWrites)"),
        180: ("click", "draft(goal,sections,proposal,commandWrites,settingsWrites)"),
    }
}

CASES = {
    *(f"W19-{n:03}" for n in [134, 135, *range(137, 140), *range(141, 168), 171, 172, 781]),
}
