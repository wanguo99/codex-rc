SITES = {
    "usage-status": {
        73: ("getAttribute", "fields(p,group,patch,thread)"),
        86: ("Git|额度", "missing(group)"),
        108: ("isVisible", "toggle(p,key,hide,secondary,true)"),
        112: ("isHidden", "toggle(p,key,show,secondary,false)"),
        272: ("Array(8)", "switching(states,workbench)"),
    }
}

CASES = {
    *(f"W20-{n:03}" for n in [1, *range(4, 10), 12, 13, 21, 22, *range(24, 28), 29, 50, 51]),
}
