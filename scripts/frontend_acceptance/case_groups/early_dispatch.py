SITES = {
    "sync-workspace": {106: ("result.cleared", "events(result)")},
    "proof-late-sync": {
        193: ("queuePendingRefresh", "cancel(event,c,holdRead,flush)", "sync"),
        198: ("schedule(true)", "schedule(event,due)", "sync"),
    },
    "shared": {
        127: ("})", "revision(calls)", "sync"),
        132: ("calls", "same(calls)", "sync"),
        137: ("calls.at", "attached(calls)", "sync"),
        142: ("calls.at", "selected(calls)", "sync"),
        146: ("})", "skipped(calls,doc,probing,versions,row,waiting,0)", "sync"),
        151: ("})", "skipped(calls,doc,probing,versions,row,waiting,1)", "sync"),
        155: ("})", "skipped(calls,doc,probing,versions,row,waiting,2)", "sync"),
        159: ("})", "skipped(calls,doc,probing,versions,row,waiting,3)", "sync"),
    },
}

CASES = {
    *(f"W22-{n:03}" for n in [*range(89, 92), *range(98, 104), *range(173, 181)]),
}
