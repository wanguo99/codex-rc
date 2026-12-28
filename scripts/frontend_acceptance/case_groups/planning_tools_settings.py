SITES = {
    "planning-tools": {
        90: ("fixture.reads", "lazy(p,withThread,fixture,summary)"),
        93: ("summary.press", "arm(p,fixture)"),
        96: ("disable.waitFor", "opened(p,withThread,fixture,key)"),
        98: ("确认关闭", "asked(p,withThread,fixture)"),
        101: ("gone", "fold(p,withThread,fixture,key)"),
        107: ("fixture.writes", "cancelled(p,withThread,fixture)"),
        111: ("isDisabled", "blocked(p,withThread,fixture)"),
        121: ("withThread", "saved(p,withThread,fixture)"),
        127: ("}", "enable(p,withThread,fixture,summary)"),
        146: ("无法读取配置", "invalid(p,withThread,fixture)"),
        153: ("count", "inherited(p,withThread,fixture)"),
        167: ("count", "readonly(p,withThread,fixture,reason,explanation)"),
        180: ("length", "stale(p,withThread,fixture)"),
    },
    "proof-late-plans": {55: ("config", "retry(panel,reads,patches)")},
}

CASES = {
    *(f"W19-{n:03}" for n in [*range(360, 369), *range(370, 385), *range(394, 419), 431]),
}
