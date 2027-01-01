SITES = {
    "system-guide": {
        105: ("Tailscale", "selected(p,'ArrowLeft')"),
        108: ("Linux 平台", "selected(p,'ArrowRight')"),
        111: ("Tailscale", "selected(p,'End')"),
        114: ("Linux 平台", "selected(p,'Home')"),
        117: ("Linux 平台", "selected(p,'ArrowDown')"),
        162: ("noopener", "external(p,anchor,name,target,traffic)"),
        180: ("text.includes", "chapter('Linux',block,index,title,text,words)"),
        239: ("text.includes", "chapter('Windows',block,index,title,text,words)"),
        304: ("text.includes", "chapter('FRP',block,index,title,text,words)"),
        359: ("text.includes", "chapter('Tailscale',block,index,title,text,words)"),
        433: ("status.innerText", "failure(p,status,trigger)"),
        436: ("clipFallback", "observeFallback(p)"),
        442: ("document.activeElement", "fallback(p,trigger,code)"),
        450: ("trigger.textContent", "reset(trigger)"),
        547: ("info.slice", "diagnostics(info,userAgent,touch)"),
    }
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [
            *range(484, 494),
            *range(508, 511),
            *range(512, 516),
            *range(529, 533),
            *range(534, 537),
            *range(549, 553),
            554,
            555,
            *range(563, 568),
            *range(569, 572),
            585,
            586,
        ]
    ),
}
