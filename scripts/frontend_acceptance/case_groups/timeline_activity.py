SITES = {
    "render-execution": {
        80: ("alert", "first(p,mode,root)"),
        83: ("加载执行", "retry(p,mode,root)"),
        86: ("groups", "pages(p,mode,groups)"),
        92: ("visible", "collapsed(groups)"),
        119: ("等待中", "entries(cmd,file,mcp)"),
        141: ("])", "copied(p,mode)"),
        147: ("isDetail", "diff(file,isDetail)"),
        157: ("active", "dialog(mode,dialog,close,entry===cmd)"),
        169: ("active", "closed(p,view,entry===cmd)"),
        187: ("groups", "older(p,mode,root,groups)"),
        194: ("重复旧", "recovered(p,mode,root,groups)"),
        213: ("tool-failed", "status(p,status)"),
        231: ("0.0", "explore(p)"),
        289: ("waitFor", "expanded(p,groups,idx,layout,false)"),
        292: ("waitFor", "expanded(p,groups,idx,layout,true)"),
    },
    "proof-mid-execution": {
        29: ("const status", "watch(first)"),
        34: ("复制输出", "summary(rows,true)"),
        38: ("复制输出", "summary(rows,false)"),
        93: ("items.length", "escape(p,list,trigger,old)"),
    },
    "mid-render": {
        158: ("retry.count", "alternative(p,mode,rows,retry)"),
        169: ("reads", "offline(p,mode,rows,earlier,retry)"),
    },
}

CASES = {
    *(
        f"W14-{n:03}"
        for n in [
            *range(34, 37),
            *range(42, 48),
            *range(50, 53),
            *range(79, 102),
            104,
            *range(107, 128),
            *range(129, 137),
            *range(138, 141),
            *range(160, 166),
        ]
    ),
}
