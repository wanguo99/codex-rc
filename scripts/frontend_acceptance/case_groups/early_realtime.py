SITES = {"sync": {191: ("seen.pending", "subscriptions(p,seen)"), 407: ("seen.reasons", "repair(p,seen)")}}

CASES = {
    *(f"W22-{n:03}" for n in [*range(2, 13), *range(39, 46), 55]),
}
