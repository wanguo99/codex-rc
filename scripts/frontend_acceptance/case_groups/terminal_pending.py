"""Ordering, invalidation and IME behavior with explicitly gated synthetic clipboard reads."""

SITES = {
    "refresh-terminal-input": {
        47: ("binary", "modifier(ctx,key)"),
        67: ("binary.length", "late(ctx,tap,resolve,by)"),
        82: (")", "layout(ctx)"),
        116: ("binary", "obsolete(ctx,next,resume)"),
        128: ("focused", "replacement(ctx)"),
        195: (")", "period(ctx,result,requests)"),
        217: (")", "composing(ctx,field,tap,by)"),
        238: (")", "hardware(ctx)"),
        260: ("prevented", "preserve(ctx,key,prevented,native)"),
        284: ("binary", "fonts(ctx)"),
    }
}
CASES = {
    f"W23-{n:03}"
    for n in (
        333,
        386,
        387,
        636,
        637,
        642,
        *range(649, 653),
        654,
        656,
        658,
        *range(660, 666),
        *range(667, 671),
    )
}
