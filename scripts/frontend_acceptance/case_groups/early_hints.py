SITES = {
    "late-system": {
        16: ("title", "hint(el,label,p)"),
        74: ("aria-selected", "tab(item,name,modules,p)"),
        134: ("当前编辑", "missing(name,p,input)"),
    },
    "links": {27: ("before", "destination(p,link,child,how)")},
}

CASES = {
    *(f"W24-{n:03}" for n in [*range(577, 581), *range(717, 731), *range(736, 739), *range(740, 744)]),
}
