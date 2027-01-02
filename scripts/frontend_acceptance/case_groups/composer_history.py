"""Keyboard, touch, cursor, recall, draft isolation and page refresh checks."""

SITES = {
    "composer-history": {
        48: ("filtered", "source(results)"),
        103: ("scrollTop", "keyboard(input,cursors,chat,at,commandWrites)"),
        185: ("window.reads", "touch(p,input,prev)"),
        189: ("prev.isEnabled", "failure(p,input,prev)"),
        194: ("prev.isDisabled", "retry(p,input,prev)"),
        220: ("正在读取", "cancel(p,reason,input)"),
        308: ("])", "accounts(p,result)"),
        366: ("复查失败", "rejected(p,input,restore)"),
        378: ("本次编辑", "replaced(input,restore)"),
        408: ("恢复上次草稿", "cleared(p,input,title,commandWrites)"),
        57: ("])", "draftJourneys(workbench)"),
        456: ("不自动重载", "defer(input,commandWrites)"),
    },
    "proof-mid-editor": {241: ("result.after", "mismatch(p)")},
    "composer-editor": {
        122: ("repair(", "paired(input)"),
        276: ("active(input)", "denied(input,p)"),
        91: ("window.calls", "cursor(input,p)"),
    },
}
CASES = {
    f"W15-{n:03}"
    for n in (
        31,
        46,
        57,
        62,
        63,
        64,
        65,
        81,
        82,
        86,
        87,
        91,
        92,
        93,
        94,
        97,
        99,
        101,
        106,
        107,
        109,
        110,
        114,
        117,
        120,
    )
}
