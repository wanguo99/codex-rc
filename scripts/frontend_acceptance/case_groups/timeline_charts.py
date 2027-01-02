SITES = {
    "render-charts": {
        37: ("])", "syntax(p,slots,cases,graph,mount,patch)"),
        58: ("results", "errors(p,results,graph,mount)"),
        104: ("workers.length", "deferred(p)"),
        111: ("workers", "queue(p)"),
        117: ("workers", "stopped(p,1)"),
        119: ("workers", "stopped(p,2)"),
        123: ("chart-error", "failed(p)"),
        134: (")", "limits(p)"),
        149: ("tick(p)", "fit(p,region,percent)"),
        169: ("scrollWidth", "keyboard(region)"),
        184: ("gone", "escape(p,dlg,trigger)"),
    }
}

CASES = {
    *(f"W13-{n:03}" for n in [*range(123, 145), 146, 147, *range(150, 153), 170, 171, 178, 182]),
}
