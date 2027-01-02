"""Check each interaction_receipts case only on its own inputs and postconditions."""

SITES = {
    "decisions-store": {
        185: ("model(t)", "locks(p)"),
        228: ("])", "delayed(p,actual)"),
        287: ("found.uncertain", "revised(found)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(753, 756), 767, *range(769, 777)]}
