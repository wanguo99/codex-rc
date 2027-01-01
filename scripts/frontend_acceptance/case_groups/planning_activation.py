SITES = {
    "review/review-task-keys": {
        68: ("waitFor", "open(p,group,key,section,panel,reads,commandWrites,lifecycleWrites,false)"),
        140: ("上次确认", "open(p,group,key,'plan',panel,reads,commandWrites,lifecycleWrites,true)"),
    },
    "review/review-plan-dismiss": {545: ("lifecycleWrites", "pending(ctx,touch,submitted,request)")},
}

CASES = {
    *(f"W19-{n:03}" for n in [679, 680, 682, 683, 685, 686, 688, 689, *range(763, 767)]),
}
