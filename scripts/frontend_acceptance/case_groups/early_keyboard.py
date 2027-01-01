SITES = {
    "system-appearance": {70: ("active(tab(next))", "navigate(key,next,dialog,tab(next))")},
    "system-guide": {
        17: ("active(close)", "introduction(panel)"),
        29: ("active(rail)", "tutorial(panel,rail,false)"),
        54: ("active(last)", "cycle(panel,last,true)"),
        57: ("active(close)", "cycle(panel,close,false)"),
        74: ("active(open)", "tutorial(panel,open,true)"),
    },
    "system-update": {
        55: ("active(close)", "version(dialog,close,trigger,true)"),
        59: ("active(trigger)", "version(dialog,close,trigger,false)"),
        89: ("GitHub", "mobile(dialog,dialog.getByRole('link',{name:/GitHub 仓库/}),true)"),
        92: ("active(close)", "mobile(dialog,close,false)"),
    },
    "system-notify-links": {39: ("fixture-device", "loadNotice(workbench)")},
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [*range(33, 37), 438, 439, 455, 460, 470, 471, 476, 477, 479, 591, 596, 599, 600]
    ),
}
