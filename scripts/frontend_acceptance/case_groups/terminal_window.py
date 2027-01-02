"""Visible viewport, pointer capture, teardown and multi-pane identity transitions."""

SITES = {
    "terminal-input": {
        178: ("messages", "observe(ctx)"),
        179: ("openReady", "opened(ctx)"),
        191: ("x >=", "move(ctx,tick)"),
        195: ("boundingBox", "maximize(ctx)"),
        196: ("还原终端", "restore(ctx,tick)"),
        201: ("after.x", "shrink(ctx,after)"),
        205: ("messages", "leave(ctx,tick)"),
    },
    "terminal-extra": {
        128: ("openFrames", "original(ctx)"),
        143: (")", "compact(ctx)"),
        145: ("gone(panel)", "back(ctx)"),
        149: ("openFrames", "reopen(ctx)"),
    },
    "late-terminal": {
        38: ("xterm-helper", "reuse(ctx)"),
        44: ("ctx.text()", "disconnect(ctx)"),
    },
    "terminal-session": {
        164: (")", "logout(terminal,openReady,managed,slot,tick)"),
    },
}
CASES = {f"W23-{number:03}" for number in (3, 6, 60, 85, 86, *range(133, 138), 144, 146, 252)}
