SITES = {
    "dismiss-events": {
        38: ("panel.isVisible", "profile(name,panel,true)"),
        40: ("detached", "profile(name,panel,false)"),
        104: ("calls", "component(name,await p.evaluate(()=>calls),true)"),
        107: ("calls", "component(name,await p.evaluate(()=>calls),false)"),
        143: ("template-scrim", "prompt(p,true)"),
        145: ("detached", "prompt(p,false)"),
    },
    "paths/paths-late-remark": {
        35: ("save.isEnabled", "confirmAgain(saved,save,confirm,rejected,updates)"),
        325: ("await click", "newWindow(await click(),prefix,origin,ticket)"),
    },
    "paths/paths-late-selection": {
        241: ("top(tabs)", "tabScroll(tabsOffset,await top(fields),fixed)"),
        251: (
            "overscrollBehavior",
            "fieldScroll(await top(tabs),tabsOffset,await top(fields),fixed,await save.boundingBox())",
        ),
    },
    "auto-theme": {
        72: ("inert", "covered(p,await state(p))"),
        105: ("light", "restoring(await state(p),true)"),
        113: ("dark", "restoring(await state(p),false)"),
    },
    "paths/settings": {172: ("requests", "escape(name,dialog,requests)")},
}

CASES = {
    *(f"W24-{n:03}" for n in [16, 17, *range(747, 760), 761, 779, 780, 782, 783]),
}
