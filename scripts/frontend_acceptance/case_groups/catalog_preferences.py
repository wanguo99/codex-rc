"""After the archived no-command check, exercise all triggers on the same isolated fixture."""

SITES = {
    "refresh-menu-actions": {
        151: (
            "assert.deepEqual(lifecycleWrites, [])",
            "preferences(ctx, archive, mobile, open, button, allSessionActions, commonSessionActions)",
        )
    }
}
CASES = {f"W09-{n:03}" for n in [*range(77, 83), *range(88, 92), 132, 133, *range(163, 199)]}
