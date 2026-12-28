"""Focus, terminal selection, confirmation paths and clipboard cancellation."""

SITES = {
    "terminal-clipboard": {
        67: ("observed", "shortcut(ctx,field,observed,tick)"),
        72: ("取消", "preview(ctx,dialog,text,index)"),
        78: ("binary.length", "cancel(ctx,dialog,index)"),
        123: ("binary", "late(ctx,action)"),
    },
    "terminal-events": {
        37: ("cancelled", "down(ctx,mobile,control,input,cancelled)"),
        104: ("binary.length", "selection(ctx,copied,sample)"),
    },
    "probes-terminal": {
        95: ("isChecked", "option(prompt,option,saves,binary)"),
        108: ("saves", "mobile(panel,input,prompt,cancel,saves,binary)"),
    },
    "proof-late-terminal": {163: ("binary", "snapshot(ctx,close,input,output)")},
    "review/review-terminal-transitions": {
        90: ("terminal-keyboard", "resume(ctx,via,options,toggle)"),
        140: ("binary", "restored(ctx,options,output,toggle)"),
        221: (")", "command(ctx,via,dialog)"),
    },
}
CASES = {
    f"W23-{i:03}"
    for i in (
        202,
        203,
        204,
        *range(210, 216),
        *range(219, 223),
        224,
        225,
        226,
        235,
        236,
        330,
        331,
        332,
        *range(334, 338),
        350,
        351,
        672,
        674,
        675,
        676,
    )
}
