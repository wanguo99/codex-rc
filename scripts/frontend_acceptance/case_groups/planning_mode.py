SITES = {
    "planning-mode": {
        55: ("getAttribute", "watch(p,switching)"),
        59: ("waitFor", "composer(mode,switching,input,commandWrites,0)"),
        64: ("wait", "composer(mode,switching,input,commandWrites,1)"),
        68: ("note", "composer(mode,switching,input,commandWrites,2)"),
        70: ("wait", "composer(mode,switching,input,commandWrites,3)"),
        72: ("wait", "composer(mode,switching,input,commandWrites,4)"),
        74: ("wait", "composer(mode,switching,input,commandWrites,5)"),
        82: ("commandWrites", "operations(switching)"),
        103: ("switching", "conflict(p,switching)"),
        114: ("isDisabled", "locked(p,mode,switching)"),
        187: ("result", "retired(p,result)"),
    },
    "refresh-plan-switch": {
        48: ("getAttribute", "layout(panel,sender)"),
        63: (
            "inputValue",
            "gesture(panel,touch,trigger===actions.at(-1),entering,sender,switches,before,revision)",
        ),
        66: ("commandWrites", "enter(p,panel,sender,switches,touch,input)"),
        108: ("writes", "stale(writes)"),
        123: ("isEnabled", "unknown(p,toggle)"),
        133: ("innerText", "disabled(toggle)"),
        210: ("isDisabled", "applying(panel,mode(panel))"),
        289: ("commandWrites", "checkbox(p,sender,input,switches,commandWrites)"),
    },
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [
            *range(318, 324),
            325,
            326,
            *range(329, 334),
            336,
            517,
            519,
            522,
            524,
            526,
            527,
            529,
            *range(531, 534),
            536,
            540,
            779,
            780,
        ]
    ),
}
