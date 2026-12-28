"""Compact slot selection, disconnect outcomes, layout changes and local focus."""

SITES = {
    "refresh-terminal-pane": {
        35: (")", "focus(ctx,n)"),
        47: (")", "opened(ctx,n,toggle,options)"),
        53: (")", "folded(ctx,n,toggle,options)"),
        75: (")", "command(ctx,options)"),
        146: (")", "temporary(ctx,kind,prompts)"),
        174: (")", "waiting(ctx,controls)"),
        190: (")", "failure(ctx)"),
        204: (")", "reconnected(ctx,instance(1))"),
        229: ("messages", "exit(ctx,stage,count)"),
        250: (")", "landscape(ctx)"),
        262: (")", "desktop(ctx)"),
        289: (")", "again(ctx,action)"),
    },
    "probes-terminal": {
        27: ("instance(n)", "remote(panel,openFrames(),binary,n,instance(n))"),
        33: ("终端", "select(p,panel,openFrames(),binary,n)"),
        128: ("instance(n)", "remote(panel,openFrames(),binary,n,instance(n))"),
    },
}
CASES = {
    f"W23-{i:03}"
    for i in (
        54,
        139,
        140,
        *range(339, 347),
        *range(379, 386),
        388,
        394,
        395,
        396,
        398,
        399,
        402,
        407,
        639,
        648,
    )
}
