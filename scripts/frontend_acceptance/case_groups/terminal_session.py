"""Session inventory, protocol feedback, intentional replacement and explicit disconnects."""

SITES = {
    "terminal-session": {
        53: ("粘贴", "notice(name,panel,binary)"),
        63: ("binary", "fallback(terminal,slot,managed,ready,send,instance,tick)"),
        94: ("起始目录", "directory(ctx)"),
        102: (")", "confirmed(ctx)"),
        104: ("断线保持", "windows(ctx)"),
        131: ("pressed", "add(ctx,n)"),
        142: ("aria-pressed", "switchPane(ctx,n)"),
        166: ("接回终端", "unknown(ctx,instance(4))"),
        204: ("终端列表", "ended(ctx)"),
        213: (")", "replace(ctx,slot,send,managed,instance,tick)"),
    },
    "terminal-extra": {
        36: ("已接回", "sibling(ctx,n,instance(n))"),
        81: ("运行中", "status(ctx)"),
    },
    "terminal-input": {216: ("binary", "capacity(ctx,i,tick)")},
    "refresh-terminal-pane": {
        137: (")", "end(ctx,instance(1))"),
        146: (")", "legacy(ctx,kind,prompts)"),
    },
}
CASES = {
    f"W23-{i:03}"
    for i in (
        42,
        *range(44, 53),
        68,
        71,
        72,
        87,
        95,
        96,
        97,
        *range(101, 106),
        *range(107, 113),
        114,
        117,
        118,
        121,
        127,
        128,
        130,
    )
}
