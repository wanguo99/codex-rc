"""Check each interaction_queue case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        356: ("另有 2 项", "queue(p)"),
        375: ("previews(p).count", "manual(p)"),
        401: ("已提交", "status(p)"),
        408: ("stack(p).count", "waiting(p)"),
        416: ("正在核对请求", "placeholder(p)"),
        421: ("active(destination)", "elsewhere(p,destination)"),
        428: ("stack(p).count", "hidden(p,question,index,tick)"),
        435: ("后台尚未提供", "delta(p,setup,question,approval,index,visibility,tick)"),
        716: ("window.fixture.reads", "suppress(p,true)"),
        720: ("window.fixture.reads", "suppress(p,false)"),
        751: ("window.fixture.reads", "overlays(workbench,fromProject)"),
    },
    "decisions-entry": {
        279: ("interaction-stack-preview", "evicted(p)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(540, 555), *range(565, 571)]}
