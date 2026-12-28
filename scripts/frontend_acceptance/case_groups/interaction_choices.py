"""Check each interaction_choices case only on its own inputs and postconditions."""

SITES = {
    "decisions-approval": {
        76: ("component(t)", "observe(p)"),
        105: ("aria-pressed", "card(p,inline,approval,options.nth(i),value,how,answers.length)"),
        114: ("component(t)", "observe(p)"),
        135: ("emitted(p)", "quick(p,approval,locator,value,how,answers.length)"),
    },
    "paths/paths-mid-remark": {
        94: ("accept", "modified(p,inline,modifier,'Enter')"),
        100: ("decline", "modified(p,inline,modifier,'Space')"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(71, 272), *range(886, 894), *range(918, 926)]}
