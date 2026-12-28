"""Check each interaction_snapshots case only on its own inputs and postconditions."""

SITES = {
    "decisions-store": {
        125: ("model(t)", "projection(p)"),
        181: ("])", "drafts(p,actual)"),
        232: ("model(t)", "wire(p)"),
        288: ("found.done", "detail(p,found)"),
        292: ("model(t)", "cleanup(p)"),
        475: ("model(t)", "eligibility(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(721, 753)]}
