SITES = {
    "reading-search": {
        186: ("})", "focus(p,details)"),
        191: ("downloads", "cancelled(dialogs,downloads)"),
        335: ("合成目标", "initial(p)"),
        338: ("分叉功能", "overview(p)"),
        343: ("手动上下文", "usage(p)"),
        347: ("innerText", "goal(p)"),
        350: ("部分详情", "partial(p)"),
        359: ("isDisabled", "disconnected(p)"),
        361: ("合成目标", "reconnected(p)"),
        364: ("isDisabled", "readOnly(p)"),
        374: ("])", "refresh(p)"),
        381: ("turn11", "activity(p,choice)"),
        382: ("向前第 9 轮", "previous(p,choice)"),
        383: ("最新一轮", "latest(p,choice)"),
        392: ("])", "replaced(p,choice)"),
    },
    "proof-mid-search": {161: (")", "download(file,data,requested)")},
}

CASES = {
    *(f"W12-{n:03}" for n in [*range(42, 58), *range(59, 62)]),
}
