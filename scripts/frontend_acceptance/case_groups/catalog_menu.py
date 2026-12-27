"""Observe the activated menu, the confirmation before cancel and the returned view."""

DIALOG = "opened(p, panel, action, cancel)"
SITES = {
    "review/review-menu-keys": {
        103: (
            "menu.isVisible()",
            "copied(p, menu, archived, group, input, action, count, reads, copies, lifecycleWrites, commandWrites)",
        ),
        142: ("assert.equal(name", DIALOG),
        145: ("assert.equal(name", DIALOG),
        149: ("不会自动开始任务", DIALOG),
        155: ("确认删除", DIALOG),
        164: (
            "lifecycleWrites",
            "cancelled(p, menu, panel, archived, group, input, action, lifecycleWrites, commandWrites)",
        ),
    },
}
CASES = {
    f"W10-{n:03}" for n in [*range(62, 66), *range(71, 75), *range(201, 208), 237, 290, 291, *range(292, 328)]
}
