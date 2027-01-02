SITES = {
    "planning-stages": {
        89: ("defaultOpen", "toggle(p,label,key,target,!defaultOpen)"),
        92: ("defaultOpen", "toggle(p,label,key,target,defaultOpen)"),
        181: ("fill", "original(goal,proposal,input,draft,commandWrites)"),
    },
    "planning-goals": {
        144: ("已暂停", "paused(p,calls)"),
        178: ("button", "status(p,status,label)"),
        200: ("编辑目标", "views(p,stage,initial)"),
    },
    "refresh-plan-return": {350: ("查看工作计划", "enter(p)")},
    "review/review-goal-transitions": {
        55: ("reads", "denied(p)"),
        76: ("alert", "corrected(p,hidden)"),
        127: ("isEnabled", "empty(p)"),
        186: ("count", 'execution(p,"attention")'),
        190: ("count", 'execution(p,"active")'),
        202: ("尚未确认", 'execution(p,"idle")'),
    },
}

CASES = {
    *(f"W19-{n:03}" for n in [173, *range(176, 195), 197, *range(200, 210), *range(215, 223), 232, 700]),
}
