SITES = {
    "system-notify-panel": {
        127: ("操作未确认", "failed(retry,on,status,history)"),
        134: ("history.at", "retried(key,retry,on,status,history,await trace())"),
        141: ("gone(status)", "successes(t,fixture,activate)"),
        157: ("history.length", "support(stub,p,on,field,history,await trace())"),
        192: ("history.length", "permission(page,result)"),
        209: ("history.length", "unready(stub,status,history,await trace())"),
        216: ("history.length", "error(stub,status,on,history)"),
        252: ("})", "subscribed(key,stub,p,off,send,history,seen)"),
        258: ("trace", "held(key,history,seen,await trace())"),
        267: ("send.count", "removed(key,stub,on,send,history,(await trace()).slice(seen.length))"),
        287: ("history.length", "retired(hold,await trace(),history)"),
        312: ("登录后", "about(panel,field)"),
        326: ("add.isEnabled", "validate(text,field,add)"),
        347: ("field.fill", "editing(key,history,field)"),
        353: ("send.waitFor", "added(key,remove,send,field,history)"),
        360: ("send.count", "cleared(key,field,send,add,history)"),
        420: (")", "receipt(key,channel,history,status,on,send)"),
        435: ("MouseEvent", "busy(send,off,history)"),
        444: (")", "left(history,send)"),
        469: ("off.isVisible", "unknown(method,requests,status,off,send)"),
    }
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [
            *range(217, 222),
            *range(226, 229),
            *range(230, 234),
            *range(235, 241),
            *range(242, 258),
            260,
            *range(264, 277),
            *range(280, 292),
        ]
    ),
}
