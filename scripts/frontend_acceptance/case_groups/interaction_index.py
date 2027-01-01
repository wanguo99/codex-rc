"""Check each interaction_index case only on its own inputs and postconditions."""

SITES = {
    "decisions-store": {
        185: ("model(t)", "reset(p)"),
        340: ("model(t)", "retiring(p)"),
        404: ("])", "subscriptions(p,result)"),
        475: ("model(t)", "parallelIndex(p)"),
        551: ("])", "publishing(p)"),
        553: ("actual.alerts", "authorization(p)"),
        636: ("})", "scheduling(p,actual)"),
        679: ("actual,", "reuse(p)"),
        683: ("model(t)", "contention(p)"),
        720: (")", "verification(p,notes)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(777, 833)]}
