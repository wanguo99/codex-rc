"""Check each interaction_input case only on its own inputs and postconditions."""

SITES = {
    "decisions-options": {
        58: ("提交答案", "fixed(p)"),
        164: ("submit.isDisabled", "content(p,input,async)"),
        166: ("option.chosen", "changed(p,input,true)"),
        168: ("option.chosen", "changed(p,input,false)"),
        189: ("maxlength", "secret(input)"),
        192: ("input.press", "blank(p,submit)"),
        195: ("input.press", "composing(p)"),
        205: ("emitted(p)", "guards(p)"),
        207: ("8000", "limit(input)"),
        211: ("8000", "finish(p,mountCard,prompt,field)"),
        228: ("option.chosen", "invalid(p)"),
    },
    "late-cards": {
        189: ("deferred.count", "asyncText(p,'disabled')"),
        194: ("deferred.count", "asyncText(p,'deferred')"),
        198: ("note.count", "asyncText(p,change)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(340, 356), *range(857, 861)]}
