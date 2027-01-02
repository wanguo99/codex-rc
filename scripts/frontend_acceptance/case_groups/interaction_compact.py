"""Check each interaction_compact case only on its own inputs and postconditions."""

SITES = {
    "proof-late-decisions": {
        39: ("emitted(p)", "editor(p,state)"),
        122: ("aria-hidden", "announce(region,title,true,windowWrites)"),
        128: ("问题甲", "announce(region,title,false,windowWrites)"),
    },
    "decisions-validity": {
        225: ("active(outside)", 'restored(p,outside,"initial")'),
        230: ("active(outside)", 'restored(p,outside,"collapse")'),
        235: ("active(outside)", 'restored(p,outside,"editor")'),
        245: ("示例消息", "status(p)"),
    },
    "decisions-approval": {
        128: ("active(accept)", "offers(p,approval,allowed)"),
        154: ("prevented", "guards(p,prevented)"),
        157: ("拒绝", "incomplete(p)"),
    },
    "paths/paths-mid-continuity": {
        159: ("text.count", "mobileFold(p,enter,text)"),
        178: ("甲的草稿", "mobileBack(p,text,windowWrites,commandWrites)"),
    },
}
CASES = {f"W18-{n:03}" for n in [272, 273, *range(276, 286), *range(295, 299)]}
