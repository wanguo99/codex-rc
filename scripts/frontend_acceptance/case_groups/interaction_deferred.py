"""Check each interaction_deferred case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        448: ("answers(p)", "candidate(p,how)"),
        451: ("count()", "enqueued(p,how)"),
        461: ("inputValue", "cancelled(p,how)"),
        463: ("Enter", "enqueued(p,'input')"),
        464: ("count()", "muted(p,how,change,tick)"),
        467: ("stack(p)", "inline(p)"),
        471: ("answers(p)", "held(p)"),
        476: ("count()", "released(p,how)"),
        481: ("排队提交", "blocked(p,false)"),
        485: ("排队提交", "blocked(p,true)"),
        486: ("关闭异步提问", "invalid(p,setup,question,approval)"),
        490: ("component(t)", "rescan(p,setup,question,approval,change,index,tick,release)"),
        526: ("answers(p)", "discarded(p,why)"),
    },
    "decisions-store": {
        475: ("model(t)", "stale(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(495, 526)]}
