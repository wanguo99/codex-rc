SITES = {
    "reading-reader": {
        355: ("following", "restored(p)"),
        377: ("false", "isolated(p,state)"),
        416: ("state", "local(state,p)"),
    },
    "proof-mid-read-state": {
        66: ("])", "archive(observed)"),
        246: ("calls", "reading(held,calls)"),
        256: ("version", "sync(p,calls,held)"),
    },
}

CASES = {
    *(f"W12-{n:03}" for n in [186, *range(188, 191), *range(192, 196), 200, 222, 226, 227, 232, 233, 237]),
}
