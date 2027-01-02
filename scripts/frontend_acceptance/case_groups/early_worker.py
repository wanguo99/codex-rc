SITES = {
    "system-pwa-notices": {
        86: ("])", "display(calls,body,ticket)"),
        110: ("])", "testNotice(calls)"),
        117: ("])", "opened(calls,origin)"),
        132: ("calls", "invalid(value,calls)"),
        144: (")", "malformed(calls)"),
        152: (")", "denied(calls,sample)"),
        209: ("])", "reused(path,current,calls,sample)"),
        210: ("}", "excluded(service,sample)"),
    }
}

CASES = {
    *(f"W24-{n:03}" for n in [*range(409, 417), 418, 419, *range(424, 427), *range(429, 433), 435]),
}
