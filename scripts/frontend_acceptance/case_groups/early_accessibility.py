SITES = {
    "system-accessibility": {
        18: ("reduced", "motion(p,'submitting',reduced)"),
        20: ("await measure", "motion(p,'awaiting_confirmation',await measure())"),
        24: ("scan-spin", "regular(regular)"),
        73: (")", "tabFocus(tab,panel)"),
        76: ("active(settings)", "restore(settings,panel)"),
        96: ("fontSize", "zoom(p,title,f,viewport)"),
        113: ("box.height", "touch(p,title,save,close)"),
        182: ("])", "focus(result)"),
        215: ("Array(9)", "dismiss(result)"),
    }
}

CASES = {
    *(f"W24-{n:03}" for n in [*range(187, 204), *range(208, 213)]),
}
