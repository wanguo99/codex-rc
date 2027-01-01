"""Check each interaction_batch case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        259: ("component(t)", "observe(p)"),
        269: ("first.innerText", "order(p,inline)"),
        277: ("answers(p)", "reuse(p,inline,how,first)"),
        280: ("answers(p)", "choose(p,inline,how,first)"),
        286: ("answers(p)", "confirmed(p,inline,how,second)"),
        290: ("second.innerText", "revise(p,inline,how,second)"),
        303: ("])", "send(p,inline,how)"),
        317: ("calls(p)", "hidden(p)"),
        324: ("answers(p)", "reveal(p)"),
        327: ("stack(p).count", "closed(p,inline)"),
    },
    "decisions-options": {
        266: ("另一题", "validate(p,mountCard,option,prompt)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(384, 427)]}
