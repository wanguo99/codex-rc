SITES = {
    "planning-panels": {
        220: ("waitFor", "unavailable(panel)"),
        224: ("waitFor", "empty(panel)"),
        244: ("getAttribute", "statuses(panel)"),
        283: ("waitFor", "history(panel,reads)"),
        288: ("isHidden", "loop(panel,reads)"),
        367: ("row.waitFor", "cancel(p,row)"),
        388: ("aborted", "walk(workbench,fixture,openMenu,phone)"),
    },
    "paths/paths-mid-plans": {
        139: ("readList", "toggle(p,action,entry,true)"),
        144: ("readList", "toggle(p,action,entry,false)"),
    },
}

CASES = {
    *(f"W19-{n:03}" for n in [48, 74, 77, 78, 80, 81, *range(83, 94), 95, 97, 99, 100, 102, 103]),
}
