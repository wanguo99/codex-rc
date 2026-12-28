SITES = {
    "planning-mode": {
        227: ("isDisabled", "sending(p)"),
        231: ("isEnabled", "failed(p,action)"),
        235: ("isDisabled", "waiting(p,action)"),
        246: ("isEnabled", "released(p,action)"),
        250: ("cancelled", "abort(p)"),
    },
    "refresh-plan-switch": {
        134: ("isDisabled", "invalid(p,panel,adjust)"),
        144: ("isDisabled", "loading(panel)"),
        149: ("isDisabled", "lock(p,panel,swipe)"),
        152: ("isDisabled", "unlock(p,panel,swipe)"),
        195: ("locked", 'tools(p,panel,"reading")'),
        202: ("locked", 'tools(p,panel,"pending")'),
        210: ("isDisabled", 'tools(p,panel,"release")'),
        214: ("data-swipe", 'tools(p,panel,"active")'),
    },
}

CASES = {
    *(f"W19-{n:03}" for n in [347, *range(355, 360), 671, 672, 675, 676, 796]),
}
