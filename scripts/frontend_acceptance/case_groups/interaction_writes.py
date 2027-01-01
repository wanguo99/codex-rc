"""Check each interaction_writes case only on its own inputs and postconditions."""

SITES = {
    "decisions-store": {
        408: ("model(t)", "commands(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(756, 767), 768]}
