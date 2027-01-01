SITES = {
    "sync-live": {
        56: ("got.accepted", "sequence(got)"),
        178: ("out.badTools", "parse(p,out)"),
        210: ("got,", "rolling(got)"),
        273: ("got.order", "merge(p,got)"),
    }
}

CASES = {
    *(f"W22-{n:03}" for n in [*range(47, 55), *range(56, 71), *range(72, 75), 77, 80, 81, 83, 84, 87]),
}
