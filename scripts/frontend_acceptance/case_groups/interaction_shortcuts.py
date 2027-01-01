"""Check each interaction_shortcuts case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        435: ("后台尚未提供", "keyboard(p,setup,question,approval)"),
        823: ("560px", "initial(p)"),
        829: ("560px", "held(p)"),
        832: ("560px", "unrelated(p)"),
        838: ("answers(p)", "free(p,end)"),
        844: ("394px", "skipped(p,flags)"),
        851: ("434px", "typing(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(573, 584), *range(606, 615)]}
