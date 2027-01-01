"""Check each interaction_reads case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        433: ("open(p).click", "empty(p)"),
        556: ("component(t)", "source(p,inline,setup,question,approval,change,index,waitRead,release,tick)"),
        566: ("count()", "stale(p,inline)"),
        577: ("fixture.reads", "background(p,inline)"),
        585: ("isDisabled", "partial(p,inline)"),
        598: ("模拟读取失败", "transient(p,inline)"),
        619: ("component(t)", "schedule(p,inline,setup,question,change,index,waitRead,release,tick)"),
        623: ("calls(p)", "denied(p,inline,fail)"),
        750: ("新标题", "renamed(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(637, 660)]}
