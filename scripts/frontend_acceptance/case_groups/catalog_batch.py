"""Selection, capacity, per-operation receipts and target-scoped lifecycle effects."""

ROW = "item,checkbox,peer,lifecycleWrites,preferenceWrites"
SITES = {
    "early-batch": {
        18: ("项目 B", f"opened(mobile,select,{ROW})"),
        30: ("checked(true)", f"row(key,true,{ROW})"),
        34: ("checked(true)", f"blocked(key,{ROW})"),
        37: ("checked(false)", f"row(key,false,{ROW})"),
        42: ("checked(true)", f"mark(mobile,true,{ROW})"),
        45: ("checked(false)", f"mark(mobile,false,{ROW})"),
    },
    "proof-early-batch": {
        164: ("input:checked", "choice(kind,options,mine,other,lifecycleWrites)"),
        181: (")", "saved(kind,body,before,mine,lifecycleWrites)"),
        253: (")", "reports(await panels(),posts)"),
        506: ("state.rows", "retired(name,state)"),
    },
    "lifecycle-checks": {
        185: ("input:disabled", "capacity(p,action)"),
        247: ("li code", "results(results,post,writes)"),
        420: ("verdicts", "preferenceLimit(verdicts)"),
    },
    "early-menu": {
        204: ("pins.includes", "touchSave(p,action,preferences,await saved,lifecycleWrites)"),
        228: ("lifecycleWrites", "touchConfirm(action,filter,entry,lifecycleWrites)"),
    },
    "probes-early-menu": {
        129: ("sent.length", "archived(mobile,select,confirm,sent)"),
        142: ("lifecycleWrites", "removed(mobile,sent,sessionRow(title),lifecycleWrites,commandWrites)"),
    },
}
CASES = {
    f"W10-{n}"
    for n in (
        135,
        136,
        140,
        145,
        146,
        *range(159, 163),
        *range(167, 170),
        *range(171, 184),
        185,
        220,
        221,
        223,
        224,
        225,
        *range(238, 242),
    )
}
