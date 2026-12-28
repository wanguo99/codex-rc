SITES = {
    "refresh-plan-redraft": {
        18: ("redraft", "available(p)"),
        32: ("redraft", "instead(p,patch)"),
        67: ("填入示例", "initial(p,text)"),
        79: ("textContent", "show(p,action,true,source,text)"),
        84: ("修改稿", "show(p,action,false,source,text)"),
        97: ("selected", "original(p,source,text,selected)"),
        107: ("修改稿", "newline(p,content)"),
        111: ("changes", "phone(p,text,progress)"),
        121: ("isEnabled", "whitespace(p,original)"),
        125: ("isDisabled", "length(p)"),
        128: ("保存到目标设备", "attachment(p,objective)"),
        143: ("controls", "saved(p,changes,objective)"),
        163: ("])", "edit(p)"),
        173: ("isEnabled", "possible(p)"),
        179: ("controls", "stale(p)"),
        190: ("controls", "denied(p,patch)"),
        207: ("data-swipe", "busy(p)"),
        245: ("replaceIfIdle", "refused(p,state)"),
    },
    "review/review-redraft-keys": {
        24: ("changes", 'keys(p,key,"open")'),
        31: ("changes", 'keys(p,key,"reset")'),
        36: ("changes", 'keys(p,key,"cancel")'),
        53: ("reviews", 'keys(p,key,"save")'),
    },
    "review/review-goal-edit": {
        30: ("填入示例", "padded(p,padded)"),
        42: ("changes", "editing(p,padded)"),
        51: ("text", "cleaned(p,changes,text)"),
        68: ("untouched", "same(p,value)"),
        80: ("])", "inside(p,changes)"),
    },
}

CASES = {
    *(
        f"W19-{n:03}"
        for n in [
            226,
            231,
            237,
            268,
            541,
            542,
            544,
            545,
            *range(548, 553),
            *range(554, 565),
            567,
            568,
            *range(570, 574),
            575,
            *range(579, 583),
            *range(691, 699),
            *range(769, 772),
        ]
    ),
}
