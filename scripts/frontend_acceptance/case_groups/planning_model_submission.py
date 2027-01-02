SITES = {
    "usage-models": {
        296: ("isChecked", "toggle(p,key,fast,true)"),
        299: ("isChecked", "toggle(p,key,fast,false)"),
        309: ("closeEvents", "model(p,key,effort,closeEvents)"),
        317: ("closeEvents", "permission(p,key,closeEvents,setup,activate)"),
        331: ("Escape", "saving(p,fields,closeEvents,true)"),
        332: ("click", "saving(p,fields,closeEvents,false)"),
        337: ("writes", "once(p,fields,closeEvents)"),
        425: ("settingsWrites", "record(p)"),
        433: ("medium", "done(p,dialog,settingsWrites,false)"),
        448: ("isDisabled", "prevented(workbench,fields)"),
        459: ("fixture-narrow", "record(p)"),
        467: ("waitFor", "done(p,dialog,settingsWrites,true)"),
    }
}

CASES = {
    *(f"W20-{n:03}" for n in [155, 158, *range(162, 170), *range(189, 198), *range(199, 205)]),
}
