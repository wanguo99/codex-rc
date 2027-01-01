SITES = {
    "responsive": {202: ("opacity", "hover(p,item,target)")},
    "probes-mid-panes": {120: ("commandWrites", "escape(p,input,query,commandWrites)")},
    "reading-reader": {239: ("seen", "anchor(p)")},
    "review/review-reading-boundaries": {
        218: ("earlier", "failed(cursors,retry,earlier,message)"),
        223: ("gaps", "retried(cursors,retry,earlier,message,gaps)"),
        346: ("isEnabled", "stopped(chat,cursors,older,retry)"),
        351: ("older.count", "previous(chat,cursors,older,retry)"),
    },
}

CASES = {
    *(f"W12-{n:03}" for n in [77, 80, 84, 99, 107, 259, 260, 265, 276]),
}
