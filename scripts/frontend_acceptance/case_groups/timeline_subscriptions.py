SITES = {
    "proof-mid-execution": {
        135: ("输出", "west(east,west,sw,controls,chat)"),
        148: ("新东侧", "east(west,sw,controls,chat)"),
    },
    "render-output": {
        94: ("results", "wire(p,results)"),
        346: ("toggle", "closed(toggle,chat)"),
        348: ("命令cmd", "opened(toggle,chat)"),
        354: ("active", "exclusive(toggle,chat)"),
        356: ("gone", "collapsed(toggle,chat)"),
        360: ("aria-expanded", "space(toggle,chat)"),
        417: ("waitFor", "empty(chat)"),
        438: ("scope", "none(controls,chat,workbench,sendLiveFrame)"),
    },
    "probes-mid-reading": {
        83: ("historical", "tap(p,command,input,historical)"),
        95: ("historical", "modal(p,detail,input,historical)"),
        99: ("commandWrites", "finished(input,historical,commandWrites)"),
    },
    "paths/paths-mid-remark": {149: ("实时甲", "keep(p,items)"), 156: ("loads", "clear(p,items)")},
}

CASES = {
    *(
        f"W14-{n:03}"
        for n in [
            3,
            5,
            7,
            *range(11, 15),
            17,
            19,
            21,
            24,
            25,
            *range(28, 31),
            33,
            40,
            141,
            *range(145, 148),
            169,
            *range(171, 176),
        ]
    ),
}
