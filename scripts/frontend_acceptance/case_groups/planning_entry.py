SITES = {
    "refresh-plan-return": {
        46: ("waitFor", "opened(p,mobile,group,name,section,panel,requests,commandWrites)"),
        59: ("active", "closed(p,section,trigger,commandWrites)"),
        93: ("requests", "back(p,input,requests,menu,goal,plan,trigger,swipe)"),
    },
    "probes-usage": {37: ("seen", "history(p,use,disclosure,seen,commandWrites,lifecycleWrites)")},
    "probes-plans": {40: ("commandWrites", "dismissed(p,name,trigger,commandWrites,lifecycleWrites)")},
    "planning-panels": {
        154: ("aria-modal", "modal(p,name,panel,sections)"),
        297: ("])", "child(panel,reads,text)"),
        310: ("}", "closeChild(p,panel)"),
        373: ("刷新", "detached(p)"),
        384: ("])", "resumed(p,row)"),
        388: ("aborted", "abort(p)"),
    },
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [
            10,
            11,
            14,
            43,
            44,
            49,
            51,
            53,
            54,
            56,
            59,
            60,
            483,
            488,
            489,
            511,
            512,
            514,
            515,
            619,
            621,
            632,
            *range(634, 637),
            667,
        ]
    ),
}
