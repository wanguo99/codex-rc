SITES = {
    "system-appearance": {
        57: ("保存设置", "tabs(dialog,n,!!options.hasTouch)"),
        81: (")", "reverse(dialog)"),
        83: ("active(close)", "forward(close)"),
        86: ("展开导航侧栏", "closed(dialog,p)"),
        127: ("data.settings.theme", "rail(p,picker,theme,data,!!options.hasTouch)"),
        139: (")", "scheme(p,mode)"),
        151: ("终端", "noTerminal(dialog)"),
        154: ("range.inputValue", "drag(p,range,width,personal)"),
        169: ("width.inputValue", "step(key,width,range)"),
        174: ("personal.revision", "discard(dialog,personal)"),
        184: ("codexRcThemePreference", "saved(p,body,value,theme,personal)"),
        285: ("取消勿扰", "remove(muted,personal)"),
        311: ("body.mutedSessions", "switches(body,state,personal)"),
    }
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [
            *range(4, 10),
            14,
            15,
            *range(19, 33),
            *range(37, 46),
            48,
            52,
            *range(54, 58),
            59,
            60,
            99,
            *range(120, 124),
            213,
            214,
        ]
    ),
}
