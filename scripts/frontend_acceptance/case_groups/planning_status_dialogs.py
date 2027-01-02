SITES = {
    "usage-status": {
        152: ("quota.waitFor", "watch(p)"),
        168: ("dialog.waitFor", "quota(p,kind,key,dialog,settingsWrites)"),
        175: ("fixture-next", "model(p,kind,key,dialog,settingsWrites)"),
        182: ("active", "close(p,kind,key,trigger,dialog,settingsWrites)"),
    }
}

CASES = {
    *(f"W20-{n:03}" for n in [*range(30, 46), *range(213, 223)]),
}
