SITES = {
    "refresh-menu-drag": {
        110: ("emitted", "commit(p,await ids(p),order,await transforms())"),
        147: ("ids(p)", "invalid(method,calls,p,await ids(p),order,await locks(p))"),
        229: ("emitted", "cancel(method,states,order,p,await emitted(p))"),
    }
}

CASES = {
    *(f"W07-{n:03}" for n in [*range(257, 262), *range(268, 273), 274, 275]),
}
