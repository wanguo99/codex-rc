SITES = {
    "late-usage": {
        57: ("inputValue", "available(p,profile,apply)"),
        59: ("isEnabled", "chosen(p,profile,apply)"),
        65: ("writes", "sent(p)"),
        95: ("isDisabled", "retained(p,model,effort,fast,profile)"),
        101: ("commands", "posted(requests,commands)"),
    },
    "paths/paths-mid-remark": {
        336: ("isDisabled", "preview(model,fast,submit,saves,false)"),
        341: ("saves", "preview(model,fast,submit,saves,true)"),
        345: ("saves", "cleared(model,fast,saves)"),
        352: ("isDisabled", "secondary(model,fast,submit,saves)"),
        355: ("saves", "omitted(model,saves)"),
    },
}

CASES = {
    *(f"W20-{n:03}" for n in [176, 185, *range(227, 233), *range(243, 248)]),
}
