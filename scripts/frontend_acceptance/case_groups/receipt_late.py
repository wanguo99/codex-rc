"""Late receipt guards, independent read schedules, mobile exits and terminal results."""

SITES = {
    "auto-polling": {95: ("])", "control(p,seen)")},
    "history-review": {332: ("核对操作", "blocked(p,commandRecords,id)")},
    "proof-late-receipts": {194: ("result.extra", "waves(result)")},
    "late-receipts": {
        35: ("operationId", "thread(p,row,id)"),
        148: ("result.pending", "batch(result)"),
    },
    "probes-records": {61: ("commandWrites", "dismiss(mode,panel,trigger,item,commandWrites,evidence)")},
    "paths/paths-late-receipts": {
        90: ("])", "late(p,panel,row,record,posts,review)"),
        97: ("commandWrites", "refreshed(panel,row,review,posts,commandWrites)"),
    },
    "paths/paths-late-selection": {122: ("posts.length", "selected(selection,posts,composer)")},
    "operation-journal": {66: ("recent[0]", "permissions(p)")},
}
CASES = {
    f"W21-{n:03}"
    for n in (3, 74, 75, 98, 102, 103, 104, 148, *range(151, 155), *range(163, 168), *range(170, 175))
}
