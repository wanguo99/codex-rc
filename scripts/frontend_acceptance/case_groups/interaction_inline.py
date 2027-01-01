"""Check each interaction_inline case only on its own inputs and postconditions."""

SITES = {
    "decisions-entry": {
        161: ("component(t)", "presentation(workbench,issue)"),
    },
    "decisions-store": {
        125: ("model(t)", "hidden(p)"),
    },
    "decisions-cards": {
        566: ("input(p).count()", "replacement(p,inline)"),
        586: ("待核对", "kept(p,inline)"),
        598: ("模拟读取失败", "readFailed(p,inline)"),
        604: ("input(p).inputValue()", "recovered(p,inline)"),
        623: ("calls(p)", "denied(p,inline,fail)"),
        649: ("收起异步提问", "submitting(p)"),
        655: ("calls(p)", "resolved(p,inline)"),
        665: ("window.fixture.reads", "notice(p,inline,state)"),
        685: ("receiptNotice", "consumed(p,inline)"),
        697: ("request-card", "filtered(p)"),
        704: ("calls(p)", "guardChecks(p,setup,patch,question,change,release,visibility)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(682, 721)]}
