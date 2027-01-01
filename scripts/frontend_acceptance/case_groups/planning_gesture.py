SITES = {
    "refresh-plan-return": {
        132: ("state", "control(p,selector)"),
        144: ("outerHTML", "control(p,await el.evaluate(n=>n.tagName))"),
        166: ("state", "outside(p,x,dx,dy)"),
        173: ("count", 'distance(p,"short")'),
        177: ("count", 'distance(p,"fast")'),
        181: ("count", 'distance(p,"slow")'),
        206: ("values", "blocked(p,body,swipe,values)"),
        233: ("reads", "preview(p,text)"),
        239: ("text.count", "parent(p)"),
        264: ("state.backs", "pop(p,state)"),
        309: ("data-swipe", "context(p,section)"),
        310: ("}", "unloaded(p,progress,swipe,tick)"),
    },
    "refresh-plan-redraft": {207: ("data-swipe", "checking(p)"), 234: ("data-swipe", "review(p)")},
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [*range(625, 629), 630, *range(649, 653), 654, 655, *range(657, 660), 664, *range(668, 671)]
    ),
}
