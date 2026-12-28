"""Independent assertions for early workbench interactions spanning two panels."""

SITES = {
    "refresh-visibility": {100: ("original.evaluate", "scan(p,complete,original)")},
    "navigation": {
        112: ("await active", "blank(p,drawer,swipe,gone)"),
        270: ("})", "account(observed,workbench)"),
        296: ("lifecycleWrites.length", "archived(workbench)"),
    },
    "system-guide": {26: ("selected: true", "guide(p,panel,rail,close)")},
    "system-update": {
        249: ("el.inert", "terminal(ctx,true)"),
        252: ("binary", "terminal(ctx,false)"),
    },
}
CASES = {"W07-022", "W07-070", "W07-076", "W22-211", "W24-466", "W24-716"}
