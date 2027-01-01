SITES = {
    "usage-models": {
        159: ("inputValue", "available(p,model,effort,fast)"),
        162: ("inputValue", "selected(p,model,effort,fast)"),
        167: ("isEnabled", "unsupported(p,effort,fast,applyModel)"),
        186: ("inputValue", "missing(p,model,effort,applyModel)"),
        193: ("isChecked", "active(p,fast)"),
        200: ("])", "converted(p,fast)"),
        213: ("isChecked", "custom(p,fast)"),
        218: ("writes", "customLost(p,fast)"),
        235: ("isDisabled", "initial(p,profile,applyProfile)"),
        239: ("isEnabled", "permission(p,profile,applyProfile)"),
        253: ("writes", "restricted(p,profile,applyProfile)"),
        265: ("limited", "blocked(p,reason,false,fields)"),
        269: ("gone", "blocked(p,reason,true,fields)"),
        394: ("])", "standalone(p,requested,model,profile)"),
        403: ("])", "mutate(p,base)"),
        416: ("inputValue", "next(model,effort,settingsWrites)"),
        418: ("inputValue", "previous(model,effort,settingsWrites)"),
    }
}

CASES = {
    *(
        f"W20-{n:03}"
        for n in [
            129,
            131,
            132,
            *range(140, 143),
            145,
            147,
            148,
            151,
            153,
            *range(159, 162),
            171,
            173,
            175,
            178,
            181,
            187,
            188,
            210,
            211,
        ]
    ),
}
