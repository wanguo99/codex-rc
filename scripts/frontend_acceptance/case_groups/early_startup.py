SITES = {
    "startup": {
        29: ("login.waitFor", "pending(shell,t,page)"),
        38: ("count = 0", "timers(page)"),
        51: ("readRetry", "manual(page,label,count,await readRetry(page),reloadLink(page))"),
        57: ("readRetry", "recovered(page,login,label,await readRetry(page))"),
        120: ("calls.filter", "incompatible(page,incompatible,calls,login)"),
        123: ("calls.includes", "recognized(login,calls)"),
    },
    "early-startup": {
        15: ("hits = 0", "timers(page)"),
        20: ("hits", "quota(page,pattern,login,hits)"),
        35: ("active(link)", "focus(page,link)"),
    },
    "proof-early-startup": {
        60: ("data-codex-startup", "before(page,login,workspace)"),
        167: ("result[1]", "matrix(result)"),
    },
}

CASES = {
    *(f"W01-{n:03}" for n in [5, 7, 8, 10, 12, *range(16, 19), *range(22, 25), 28, 29, 30]),
}
