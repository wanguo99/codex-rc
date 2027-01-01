"""Check each interaction_layout case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        614: ("aborted", "abort(p,inline)"),
        851: ("434px", "geometry(t,component,setup,tick,approval,question)"),
        871: ("420", "attachment(p,tick)"),
        877: ("420", "editor(p,false)"),
        888: ("480", "editor(p,true)"),
        895: ("interaction-answer-in-workspace", "answer(p,false)"),
        904: ("404", "answer(p,true)"),
        920: ("space()", "list(p,space)"),
        926: (
            "space()",
            "removed(p,space,t,component,setup,tick,question)",
        ),
    },
    "decisions-options": {
        131: ("scrollTop", "option(p,target)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(584, 606), *range(615, 619)]}
