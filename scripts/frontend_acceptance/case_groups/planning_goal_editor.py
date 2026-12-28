SITES = {
    "planning-goals": {
        142: ("create", "choices(p,calls)"),
        153: ("settingsWrites", "saved(p,calls,input,commandWrites,settingsWrites)"),
        214: ("tap", "form(p,name,opts)"),
        229: ("writes", "cancel(p,name,opts)"),
        249: ("writes", "implicit(p,patch,block)"),
        264: ("stage", "record(p)"),
        273: ("inputValue", "preflight(p,opts,reason)"),
        287: ("prior", "original(p)"),
        290: ("范围不匹配", "rejected(p,false)"),
        294: ("暂不可查", "rejected(p,true)"),
        301: ("writes", "retry(p,s)"),
        321: ("checks", "unknown(p,s)"),
        339: ("waitFor", "savedDraft(p,draft,key,true)"),
        341: ("gone", "savedDraft(p,draft,key,false)"),
        366: ("inputValue", "forbidden(p,override,label)"),
        370: ("暂时无法开始", "blocked(p)"),
        387: ("已发送", 'launch(p,"sent")'),
        392: ("尚未确认", "manual(p,stage,create,initial)"),
    }
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [
            225,
            *range(228, 231),
            234,
            *range(240, 259),
            261,
            262,
            264,
            *range(269, 274),
            *range(285, 290),
            293,
            *range(296, 299),
            301,
            *range(304, 312),
            784,
        ]
    ),
}
