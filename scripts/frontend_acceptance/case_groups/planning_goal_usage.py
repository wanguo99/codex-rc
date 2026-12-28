SITES = {
    "refresh-plan-usage": {
        34: ("usage", "zero(p)"),
        40: ("readings", "hidden(p)"),
        46: ("仅反映", "foreground(p)"),
        50: ("usage", "origin(p)"),
        58: ("usage", "origin(p)"),
        64: ("doesNotMatch", "missing(p,update,click)"),
        75: ("readings", "before(p)"),
        84: (")", "resumed(p)"),
        91: ("正在处理", "priority(p)"),
        131: ("isEnabled", "quiet(p)"),
        161: ("readings", "started(p)"),
        178: ("readings", "ended(p)"),
        203: ("readings", "draft(p,restore)"),
        216: ("isEnabled", "receipt(p,false)"),
        225: ("reviews", "receipt(p,true)"),
        237: ("usage", "file(p,objective)"),
    }
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [
            *range(212, 215),
            223,
            *range(583, 590),
            *range(592, 595),
            597,
            598,
            600,
            *range(604, 607),
            610,
            611,
        ]
    ),
}
