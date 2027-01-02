"""Check each interaction_single case only on its own inputs and postconditions."""

SITES = {
    "decisions-options": {
        150: ("screen(t, inline)", "observe(p)"),
        158: ("默认", "submit(answer,inline,async,how,true)"),
        174: ("说明", "submit(how==='Enter'?input:submit,inline,async,how,false)"),
    },
    "paths/paths-mid-remark": {
        77: ("emitted(p)", "text(p,answer,modifier,inline,true)"),
        82: ("one: [text]", "text(p,answer,modifier,inline,false)"),
        113: ("emitted(p)", "modified(p,modifier,inline,'ArrowDown')"),
        117: ("emitted(p)", "modified(p,modifier,inline,'ArrowUp')"),
        120: ("乙", "modified(p,modifier,inline,'Enter')"),
        124: ("甲", "modified(p,modifier,inline,'Space')"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(356, 384), *range(878, 886), *range(894, 918), *range(926, 942)]}
