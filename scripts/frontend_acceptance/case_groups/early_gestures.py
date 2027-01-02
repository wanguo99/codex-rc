SITES = {
    "early-navigation": {
        43: ("input.isVisible", "rejected(x,dx,target===input,input,activeGesture,menu)"),
        133: ("Codex RC", "denied(status,await loaded,p,lifecycleWrites)"),
    },
    "auto-gestures": {
        59: ("status()", "settled(await status(),await emitted(p),true)"),
        76: ("])", "settled(await status(),await emitted(p),false)"),
    },
    "refresh-menu-frame": {
        29: ("items(common)", "collapse(method,upper,await items(upper),await items(common),initial)"),
        115: ("metrics.buttons", "compact(width,metrics)"),
    },
    "review/review-workspace-click": {97: ("selector", "outside(selector,ctx,banner(p),full(p))")},
}

CASES = {
    *(f"W07-{n:03}" for n in [*range(93, 96), 98, 99, 107, 108, *range(116, 119), 130, 406, 408]),
}
