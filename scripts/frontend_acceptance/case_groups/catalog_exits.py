"""The focus destination depends on both the entry point and the cancellation action."""

SITES = {
    "early-menu": {
        21: ("lifecycleWrites", "createExit(exit,d,lifecycleWrites)"),
        47: ("新名称", "inline(entry,archive,rename,lifecycleWrites)"),
        110: ("lifecycleWrites", "exitTouch(action,exit,menu,target,lifecycleWrites)"),
    },
    "proof-early-menulifecycle": {
        259: ("lifecycleWrites", "exitDesktop(inline,rename,exit,modal,anchor,menu,lifecycleWrites)"),
    },
    "lifecycle-checks": {
        355: ("lifecycleWrites", "exitRestore(exit,d,menu,lifecycleWrites)"),
    },
    "lifecycle": {
        253: ("])", "manual(p,menu)"),
        283: (")", "renamed(entry,next,d,lifecycleWrites)"),
    },
    "probes-early-menu": {
        171: ("lifecycleWrites", "fromSearch(mobile,p,statusFilter,search,lifecycleWrites,commandWrites)"),
        181: (
            "commandWrites",
            "created(mobile,sessionRow(title),deviceFilter,search,lifecycleWrites,commandWrites)",
        ),
    },
}
CASES = {
    f"W10-{n:03}"
    for n in (69, 83, 91, 92, *range(94, 102), 189, 190, 194, 195, 208, 209, *range(211, 217), 242, 243)
}
