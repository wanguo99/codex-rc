"""Check each interaction_echo case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        797: ("result.ignored", "previews(p,question())"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(526, 540)]}
