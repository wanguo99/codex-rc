"""Check each interaction_hiding case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        216: ("answers(p)", "blocked(p,mode,ignored)"),
        253: ("关闭异步提问", "exercise(workbench,mode)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(427, 478)]}
