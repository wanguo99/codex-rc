SITES = {
    "system-update": {
        48: ("external", "noRights(dialog,reads)"),
        111: ("admin/updates", "redDot(trigger,reads)"),
        126: ("box.waitFor", "open(trigger,settings,box)"),
        176: ("service-notice", "captured(p,progress,reason)"),
        179: ("service-notice", "restored(p,progress,reason)"),
        204: ("模拟版本状态错误", "feedback(box,false)"),
        208: ("模拟检查被拒绝", "feedback(box,true,posts.at(-1).operationId)"),
        215: ("status", "cleared(box)"),
    },
    "system-update-policy": {
        227: ("period.isDisabled", "disabled(start,save,check,period,strategy)"),
        230: ("正在检查", "checking(p,start)"),
    },
}

CASES = {
    *(f"W24-{n:03}" for n in [590, 602, 610, 611, 620, 651, 694, 713, 714]),
}
