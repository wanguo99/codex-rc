"""Individually identify the state alternatives in the catalog and chat header."""

SITES = {
    "catalog-status": {
        24: ("info[0]", "loaded(info[0])"),
        61: ("])", "failure(labels)"),
        89: ("state.textContent()", "connection(p, patch, state, live, cold)"),
    },
    "shared": {
        29: (")", "expired(p, endpoint, commandWrites, lifecycleWrites, writes.slice(offset))"),
    },
}
CASES = {f"W08-{n:03}" for n in [*range(16, 19), *range(22, 28), *range(79, 94), *range(111, 114)]}
