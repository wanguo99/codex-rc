SITES = {
    "refresh-plan-return": {
        31: ("open()", "draft(p)"),
        46: ("waitFor", "opened(p,section,group,mobile,panel,requests,commandWrites)"),
        59: ("active", "closed(p,section,trigger,commandWrites)"),
    },
    "planning-panels": {
        154: ("aria-modal", "dialog(p,name,panel,sections)"),
        161: ("last", "cycle(name,controls,true)"),
        164: ("first", "cycle(name,controls,false)"),
        168: ("当前会话", "escape(p,name,panel)"),
        169: ("openMenu", "guard(p,name,panel)"),
        172: ("gone", "overlay(p,name,panel)"),
        195: ("isVisible", "drag(p,name,panel,false)"),
        199: ("isVisible", "drag(p,name,panel,true)"),
        202: ("gone", "dismissed(p,name,panel)"),
    },
    "review/review-task-keys": {
        68: ("waitFor", "keyboard(p,group,key,section,panel,reads,commandWrites,lifecycleWrites)")
    },
    "probes-plans": {40: ("commandWrites", "touch(p,name,trigger,commandWrites,lifecycleWrites)")},
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [12, 15, 45, 58, *range(61, 70), *range(71, 74), 484, 513, 516, 633, 681, 684, 687, 690]
    ),
}
