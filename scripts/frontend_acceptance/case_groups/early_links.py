SITES = {
    "system-notify-links": {
        39: ("fixture-device", "linked(p,reads)"),
        117: ("deviceFilter", "device(dest,deviceFilter,attempts,commandWrites)"),
        143: ("count", "invalid(p,count,input)"),
        146: ("input.inputValue", "expired(p,count,input)"),
        198: ("flight", "retired(p,locked,reads)"),
        203: ("reads", "replaced(p,locked,reads)"),
        235: ("notifications/open", "initial(mode,p,calls,login,workspace)"),
    },
    "paths/paths-late-notices": {
        69: ("commandWrites", "directory(p,thread,deviceFilter,reads,result,commandWrites,lifecycleWrites)")
    },
    "system-notify-preferences": {
        81: ("autoInteractionPopup", "empty(personal,categories)"),
        115: ("categories", "remount(panel,requests,follow,categories)"),
    },
}

CASES = {
    *(f"W24-{n:03}" for n in [223, 338, *range(441, 447), 448, 449, 451, *range(461, 464)]),
}
