SITES = {
    "planning-tools": {
        185: ("summary.tap", "waiting(p,withThread,fixture)"),
        188: ("未单独设置", "inherited(p,withThread,fixture)"),
        196: ("fixture.operations", "declined(p,withThread,fixture)"),
        200: ("reviewed.count", "folded(p,withThread,fixture)"),
        204: ("当前账号配置已关闭", "off(p,withThread,fixture)"),
        213: ("writes", "accepted(p,withThread,fixture,tools,t)"),
    },
    "proof-late-plans": {82: ("isEnabled", "confirmed(panel,pending,lookups,reads,patches)")},
}

CASES = {
    *(f"W19-{n:03}" for n in [*range(386, 394), *range(422, 428)]),
}
