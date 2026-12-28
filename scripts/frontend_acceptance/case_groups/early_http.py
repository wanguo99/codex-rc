SITES = {
    "sync-reads": {
        51: ("out.pre", "slots(p,out)"),
        159: ("data.notices", "pressure(p,data)"),
        201: (")", "network(p,data)"),
        258: (")", "identity(p,data)"),
        309: ("got.events", "deadlines(p,got)"),
    }
}

CASES = {
    *(f"W22-{n:03}" for n in [*range(135, 138), *range(139, 157), *range(158, 168), *range(169, 173)]),
}
