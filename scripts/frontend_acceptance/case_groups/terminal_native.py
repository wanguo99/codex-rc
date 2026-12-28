"""Phone terminal software/hardware keys, event boundaries and touch cancellation."""

SITES = {
    "terminal-input": {
        37: ("waitText(ctx", "control(ctx)"),
        51: ("waitText(ctx", "shortcut(ctx,key)"),
        63: ("aria-pressed", "select(ctx,key,b)"),
        67: ("aria-pressed", "consume(ctx,key,b)"),
        71: ("aria-pressed", "cancel(ctx,key,b,expected)"),
        79: ("}", "buffer(ctx,tick)"),
        111: ("waitText(ctx", "transfer(ctx,type)"),
        131: ("inputValue", "ime(ctx,k,expected)"),
        162: ("getSelection", "touch(ctx,kind,line)"),
    },
    "refresh-terminal-native": {
        50: ("focused(field)", "transition(ctx,keys,field)"),
        94: (")", "inactive(ctx,mode,field,untouched,tick)"),
        97: ("inputValue()", "reactivated(ctx,field)"),
        121: ("metrics()", "clip(ctx,metrics,45)"),
        126: ("metrics()", "clip(ctx,metrics,32)"),
        137: ("shift.tap()", "release(p,shift)"),
        143: (")", "color(ctx,key,before,after)"),
    },
}
CASES = {
    f"W23-{number:03}"
    for number in (
        147,
        148,
        159,
        162,
        163,
        164,
        *range(166, 177),
        *range(178, 184),
        *range(185, 189),
        *range(238, 242),
        409,
        *range(631, 636),
        644,
        645,
    )
}
