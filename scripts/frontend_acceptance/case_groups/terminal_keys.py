"""Per-position command keyboard, one-shot modifiers and reading mode on a mock WebSocket."""

SITES = {
    "refresh-terminal-keys": {
        39: (")", "shift(ctx,page,i)"),
        44: ("settle(ctx", "letter(ctx,page,i,j)"),
        95: ("binary.length", "cancel(ctx,dialog)"),
        99: ("settle(ctx", "control(ctx,page,char)"),
        109: ("settle(ctx", "plain(ctx)"),
        119: ("aria-expanded", "expanded(ctx)"),
        138: ("settle(ctx", "command(ctx,key)"),
        146: ("aria-pressed", "modifier(ctx,key,true)"),
        149: ("aria-pressed", "modifier(ctx,key,false)"),
        168: ("settle(ctx", "switches(ctx)"),
        175: (")", "collapsed(ctx)"),
        178: ("settle(ctx", "released(ctx)"),
        202: (")", "read(ctx,tap,settle)"),
        210: ("focused", "screen(ctx,focused)"),
        216: (")", "system(ctx)"),
        219: ("aria-expanded", "hidden(ctx)"),
        222: ("settle(ctx", "edges(ctx)"),
        225: ("aria-pressed", "retained(ctx)"),
    }
}
CASES = {f"W23-{number:03}" for number in (392, *range(414, 456), 459, *range(463, 631), 643)}
