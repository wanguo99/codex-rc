"""Mismatched receipt guards, text fallback ambiguity and scoped image ownership."""

SITES = {
    "delivery-state": {
        98: (")", "fallback(p,measures)"),
        201: ("})", "visible(state)"),
        235: ("})", "images(result)"),
        503: ("result.log", "readiness(result)"),
    },
    "proof-mid-delivery-state": {
        140: ("])", "refused(rows)"),
        208: (")", "binding(result)"),
    },
}
CASES = {
    f"W17-{n:03}"
    for n in (
        2,
        3,
        4,
        5,
        6,
        7,
        8,
        9,
        56,
        57,
        58,
        59,
        71,
        72,
        73,
        85,
        86,
        87,
        89,
        *range(91, 102),
        106,
        107,
        110,
        113,
        114,
        115,
        116,
        117,
        167,
    )
}
