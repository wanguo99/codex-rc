SITES = {
    "system-assets": {
        83: ("r[0]", "entry(r)"),
        107: ("true, false", "cancel(r)"),
        145: (")", "defer(r)"),
        213: ("scope(key)", "guard(key,scope,callback)", "sync"),
    }
}

CASES = {
    *(f"W24-{n:03}" for n in [150, *range(152, 155), *range(156, 161), *range(162, 184), 185, 186]),
}
