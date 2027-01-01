"""Per-key effects of phone modifiers and capture-only exceptions."""

SITES = {
    "late-terminal": {
        25: ("getAttribute('title')", "hint(ctx,control,label)"),
        113: ("String.fromCharCode", "keyboard(ctx,input,initial,codes,tick)"),
        161: ("aria-pressed", "assisted(ctx,input,ctrl,states,tick)"),
        176: ("bytes(ctx", "choice(ctx,ctrl,alt,0)"),
        181: ("bytes(ctx", "choice(ctx,ctrl,alt,1)"),
        185: ("bytes(ctx", "choice(ctx,ctrl,alt,2)"),
        221: ("bytes(ctx", "systemPaste(ctx)"),
    },
    "late-terminal-alt": {29: ("ctx.text()", "capture(ctx,input,tick)")},
}
CASES = {
    f"W23-{number:03}"
    for number in (
        244,
        245,
        247,
        248,
        250,
        255,
        *range(261, 273),
        *range(274, 285),
        *range(286, 291),
        *range(292, 304),
        *range(305, 323),
        325,
        326,
        327,
    )
}
