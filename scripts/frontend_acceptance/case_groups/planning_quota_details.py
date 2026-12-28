SITES = {
    "usage-quota": {
        43: ("title", "stale(quota)"),
        50: ("title", "summary(times)"),
        55: ("times.last", "reverse(times)"),
        57: ("times.count", "separate(p,times)"),
        76: ("重置", "times(p,mount,patch)"),
        102: ("未知", "details(p,panel,progress,limits,patch)"),
        107: ("上次有效额度", "unavailable(p,panel,patch)"),
        150: ("innerText", "background(p,field)"),
        155: ("innerText", "visible(p,field)"),
    },
    "usage-status": {
        173: ("active", "focus(p,dialog,only)"),
        182: ("active", "closed(p,kind,trigger,dialog,key,settingsWrites)"),
        211: ("active", "backdrop(p,title,panel,origin)"),
    },
}

CASES = {
    *(
        f"W20-{n:03}"
        for n in [
            55,
            *range(73, 76),
            *range(78, 83),
            *range(84, 87),
            *range(89, 97),
            98,
            *range(102, 110),
            111,
            112,
            *range(114, 120),
            121,
        ]
    ),
}
