"""Check each interaction_locks case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        251: ("submitted: true", "submitted(p,mode)"),
        405: ("isDisabled", "uncertain(p)"),
        586: ("待核对", "incomplete(p,inline)"),
        634: ("component(t)", "guard(p,question())"),
        672: ("answers(p)", "returning(p,inline,state,host)"),
        677: ("component(t)", "scope(p,setup,question,approval,change,tick)"),
        686: ("answers(p)", "receipt(p,inline,setup,change,release,waitRead,tick)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(619, 637)]}
