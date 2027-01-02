SITES = {
    "render-markup": {
        225: ("active", "inline(scroll)"),
        231: ("active", "opened(dialog,close)"),
        245: (")", "scrolling(region)"),
        249: ("copies", "copied(p,dialog)"),
        253: ("active", "closed(dialog,open,false)"),
        258: ("active", "closed(dialog,open,true)"),
        263: ("active", "closed(dialog,open,false)"),
        268: ("3)", "snapshot(dialog,scroll)"),
        270: ("gone", "overflow(p,scroll,patch,table)"),
        283: ("1002", "large(p)"),
        289: ("value", "cells(value)"),
    },
    "probes-mid-reading": {
        46: ("discussion", "draft(input)"),
        57: ("chat-reading", "entered(p,input)"),
        66: ("commandWrites", "left(p,input,commandWrites)"),
    },
}

CASES = {
    *(f"W13-{n:03}" for n in [103, *range(107, 116), *range(117, 120), 122, 193]),
}
