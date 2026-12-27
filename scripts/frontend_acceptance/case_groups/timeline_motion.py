SITES = {
    "reading-motion": {
        136: ("counts", "intents(p,counts)"),
        144: ("scrollHeight", "follow(p,chat)"),
        192: ("before + diff", "arrow(key,slider,before)"),
        197: ("isHidden", "reply(p,chat)"),
        359: ("saved.fraction", "mark(p,saved)"),
        380: ("records.length", "stored(p)"),
        383: ("records.at", "cleared(p)"),
        386: ("timeline(t)", "observe(p)"),
        392: ("retries.value", "online(p)"),
        404: ("records.length", "flush(p,action,count)"),
    },
    "proof-mid-motion": {
        64: ("Math.sign", "native(chat,key,after,before)"),
        100: ("hasPointerCapture", "mouse(p,x,y,progress,slider)"),
        129: ("dragging", "touch(p,slider,rect)"),
    },
}

CASES = {
    *(
        f"W12-{n:03}"
        for n in [
            *range(113, 125),
            129,
            130,
            *range(132, 138),
            142,
            143,
            206,
            207,
            209,
            210,
            *range(213, 218),
            234,
            235,
        ]
    ),
}
