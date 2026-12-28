SITES = {
    "refresh-release": {
        65: ("elementHandle", "header(p,inline)"),
        122: ("inspect()", 'indicator(notice,"restart")'),
        124: ("inspect()", 'indicator(notice,"update")'),
        130: ("inspect()", 'indicator(notice,"network")'),
        133: ("motion", "chat(workbench,phone)"),
    }
}

CASES = {
    *(f"W22-{n:03}" for n in [134, 212, 214, *range(219, 222)]),
}
