"""Check each interaction_gestures case only on its own inputs and postconditions."""

SITES = {
    "probes-decisions": {
        25: ("选择丙", "next(p,false,windowWrites,commandWrites)"),
        29: ("选择甲", "next(p,true,windowWrites,commandWrites)"),
        39: ("windowWrites", "hidden(p,stack,windowWrites,commandWrites)"),
        85: ("windowWrites", "queued(bubble,cancel,windowWrites,commandWrites)"),
        92: ("仅本页待发", "cancelled(bubble,cancel,field,windowWrites,commandWrites)"),
        97: ("windowWrites", "folded(p,field,windowWrites,commandWrites)"),
    },
    "paths/paths-mid-continuity": {
        178: ("甲的草稿", "previous(text,windowWrites,commandWrites)"),
        183: ("乙的草稿", "retained(text,windowWrites,commandWrites)"),
    },
    "paths/paths-late-selection": {
        162: ("interactionWrites", "title(p,touch,spot,collapse,interactionWrites)"),
    },
    "review/review-late": {
        160: ("interactionWrites", "wheel(stack,fullyInside,interactionWrites,windowWrites)"),
        179: ("interactionWrites", "buttons(stack,actions,fullyInside,interactionWrites,windowWrites)"),
    },
    "review/review-workspace-click": {
        238: (")", "first(ctx,mobile,full)"),
        242: ("查看待处理交互", "last(ctx,mobile,full)"),
        280: (")", "reading(ctx,field,full,true)"),
        287: (")", "reading(ctx,field,full,false)"),
        345: (")", "priority(ctx,input,full)"),
        352: (")", "back(ctx,input,full)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(872, 878), *range(942, 952), 954]}
