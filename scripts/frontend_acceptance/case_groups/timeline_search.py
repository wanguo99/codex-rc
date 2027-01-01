SITES = {
    "reading-search": {
        50: ("active(q)", "opened(p,q,chat)"),
        57: ("2 / 2", "match(p,q,status)"),
        59: ("1 / 2", "stepped(p,status,false)"),
        62: ("2 / 2", "stepped(p,status,true)"),
        64: ("1 / 1", "literal(p,status)"),
        72: ("message-match", "cleared(p,q)"),
        96: ("1 / 1", "expanded(p,status)"),
        131: ("scans.length", "untouched(dialog,q,scans)"),
        134: ("more.waitFor", "started(dialog,scans)"),
        136: ("more.isDisabled", "revised(dialog,q,more,scans)"),
        145: ("cursor", "paged(dialog,scans)"),
        153: ("加载更多原文", "preview(dialog,offsets)"),
        155: ("gone", "dismissed(dialog,offsets)"),
        169: ("historyDialog", "keyboardHistory(p,history)"),
        177: ("Escape", "actions(p)"),
        265: ("100 页", "limit(p,false)"),
        271: ("200", "limit(p,true)"),
    },
    "paths/paths-early-remark": {
        312: ("3 / 3", "capture(q)"),
        315: ("1 / 3", "moved(q,current,commandWrites,0)"),
        318: ("2 / 3", "moved(q,current,commandWrites,1)"),
        321: ("3 / 3", "moved(q,current,commandWrites,2)"),
        324: ("2 / 3", "moved(q,current,commandWrites,3)"),
        342: ("inputValue", "moved(q,current,commandWrites,4)"),
        394: ("itemIds", "failed(dialog,preview,error,itemIds)"),
        400: ("itemIds", "retried(preview,error,itemIds,warning)"),
        405: ("preview.count", "closed(dialog,preview,error,warning)"),
        411: ("commandWrites", "restarted(dialog,preview,error,scans,commandWrites)"),
    },
}

CASES = {
    *(
        f"W12-{n:03}"
        for n in [
            *range(1, 5),
            *range(10, 13),
            15,
            18,
            20,
            21,
            23,
            24,
            26,
            27,
            29,
            30,
            32,
            *range(34, 37),
            41,
            *range(256, 259),
            *range(267, 276),
        ]
    ),
}
