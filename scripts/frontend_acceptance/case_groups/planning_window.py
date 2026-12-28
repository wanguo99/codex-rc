SITES = {
    "paths/paths-mid-remark": {
        280: ("position()", "observe(dialog)"),
        284: ("position", 'modified(dialog,modifier,"ArrowLeft",x,y)'),
        287: ("position", 'modified(dialog,modifier,"ArrowUp",x,y)'),
        290: ("position", 'modified(dialog,modifier,"ArrowRight",x,y)'),
        293: ("position", 'modified(dialog,modifier,"ArrowDown",x,y)'),
        302: (")", 'modified(dialog,modifier,"Home",x,y)'),
    },
    "planning-panels": {
        43: ("active", "focus(plan)"),
        45: ("box", "observe(plan)"),
        51: ("check", 'arrow(plan,"ArrowLeft",original)'),
        54: ("check", 'arrow(plan,"ArrowUp",original)'),
        57: ("check", 'arrow(plan,"ArrowRight",original)'),
        60: ("check", 'arrow(plan,"ArrowDown",original)'),
        80: ("onpointermove", "drag(plan,original)"),
        82: ("check", "switchSession(p,open,plan,header(p))"),
        100: ("waitFor", "late(p,panel)"),
    },
    "review/review-plan-dismiss": {
        131: ("keep(ctx)", "touchMove(ctx,touch,launch)"),
        472: ("展开导航侧栏", "observeReturn(p)"),
        474: ("closed", "list(ctx)"),
    },
}

CASES = {
    *(f"W19-{n:03}" for n in [*range(20, 25), 27, 28, *range(31, 35), 38, *range(491, 511)]),
}
