SITES = {
    "render-messages": {
        14: ("aria-expanded", "clock(p,clock,full,true)"),
        17: ("aria-expanded", "clock(p,clock,full,false)"),
        41: ("已复制", "copied(p,copy,user)"),
        42: ("复制", "recovered(p,copy)"),
        46: ("strong", "model(p)"),
        153: ("reads.length", "pending(p,more)"),
        176: ("emitted", "agent(p,more)"),
        228: ("用户正文", "first(chat,calls,more)"),
        237: ("window.copied", "last(p,chat,calls,more)"),
        271: ("bubble", "imageLines(bubble)"),
        278: ("releases", "jpeg(p,bubble,retry)"),
        288: ("releases", "cancelled(p,bubble)"),
        293: ("retry", "loaded(p,bubble)"),
    },
    "proof-mid-render": {44: ("timestamp-full", "hover(type,clock,title)")},
}

CASES = {
    *(f"W13-{n:03}" for n in [3, 4, 6, *range(12, 22), 24, 27, 28, 30, *range(32, 35)]),
}
