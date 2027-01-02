SITES = {
    "navigation": {
        58: ("aria-valuenow", "drag(p,sep)"),
        68: ("width()", "size(key,n,sep)"),
        83: ("width()", "cancelled(ev,sep)"),
        105: ("rail-version", "forward(drawer)"),
        146: ("codexRcOpenSession", "mobile(p,open,input)"),
        153: ("窗口内全屏", "toggle(p,input)"),
        159: ("input.waitFor()", "restored(p,input)"),
        164: ("chat-fullscreen", "listed(p)"),
        166: ("input.waitFor()", "reopened(p,input)"),
        174: ("chat-fullscreen", "revoked(p)"),
        270: ("})", "stored(observed)"),
        281: ("历史项目", "older(p,await first,lifecycleWrites)"),
        313: ("lifecycleWrites.length", "discarded(mismatch,p,lifecycleWrites)"),
    }
}

CASES = {
    *(f"W07-{n:03}" for n in [*range(11, 21), 26, 34, 50, 51, *range(55, 58), 59, 67, 68, 75, 80, 81, 84]),
}
