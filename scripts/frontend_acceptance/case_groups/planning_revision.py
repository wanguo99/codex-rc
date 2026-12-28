SITES = {
    "refresh-plan-return": {
        299: ("一步", "preserve(p,progress,tick)"),
        359: ("detail.evaluate", "same(p,detail)"),
        366: ("reads", "scroll(p,body,initial)"),
    },
    "refresh-plan-usage": {
        91: ("正在处理", "busy(p)"),
        131: ("isEnabled", "quiet(p)"),
        151: ("usage", "failure(p,error)"),
    },
}

CASES = {
    *(f"W19-{n:03}" for n in [46, 50, 55, 106, 107, *range(641, 648)]),
}
