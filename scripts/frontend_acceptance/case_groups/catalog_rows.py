"""Choose rows with the real workspace and check the paint after returning from chat."""

SITES = {
    "proof-early-organization": {
        210: ("aria-expanded", "expanded(mobile,more(target),group(target))"),
        215: ("aria-expanded", "closed(mobile,more(target),group(target))"),
        221: ("mobile-chat", "same(mobile,p,row(target),group(target))"),
        229: ("已置顶", "pinned(false,pin,target)"),
        232: ("}", "choose(p,mobile,sessionRow)"),
    },
    "early-organization": {
        21: ("mobile-chat", "pinned(true,selected,entry)"),
        140: ("ArrowUp", "blocked('up',row,more,preferenceWrites,sessionOrderWrites)"),
        145: ("aria-expanded", "blocked('down',row,more,preferenceWrites,sessionOrderWrites)"),
        149: ("aria-current", "keyboard(key,row,more,preferenceWrites,sessionOrderWrites)"),
    },
}
CASES = {f"W08-{n:03}" for n in (71, 73, 74, 130, 131, 132, 133)} | {
    f"W09-{n:03}" for n in (61, 62, 63, 64, 69, 70, 75, 76, 84, 85, 86, 87, 130, 131, 136, 137, 138, 139)
}
