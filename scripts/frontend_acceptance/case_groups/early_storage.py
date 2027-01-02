SITES = {
    "system-storage": {
        82: ("old, scoped", "local(result)"),
        109: ("result[k]", "recover(k,result)"),
        171: ("view.cleared", "restore(view)"),
        291: (")", "scopes(v)"),
        376: (")", "stale(v)"),
        419: ("v.records", "prepare(v)"),
    },
    "system-appearance": {246: ("statusFields", "empty(order)")},
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [*range(106, 113), 114, 116, 117, 119, 128, *range(130, 134), 136, 139, 144, 145, 147]
    ),
}
