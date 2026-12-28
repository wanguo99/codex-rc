SITES = {
    "planning-tools": {
        237: ("isDisabled", "blocked(p,fixture,apply,reason)"),
        251: ("gone", "invalidate(p,fixture,invalid,apply)"),
        253: ("writes", "verify(p,fixture,patch,ready,target,apply,summary)"),
    },
    "refresh-plan-switch": {
        210: ("mode", "lock(p,panel,mode,true)"),
        212: ("mode", "lock(p,panel,mode,false)"),
    },
}

CASES = {
    *(f"W19-{n:03}" for n in [*range(432, 441), *range(442, 449), 794]),
}
