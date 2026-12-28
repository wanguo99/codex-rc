"""Check each interaction_dismiss case only on its own inputs and postconditions."""

SITES = {
    "decisions-cards": {
        221: ("window.fixture.previews", "sent(p,true)"),
        230: ("关闭异步提问", "absent(p,props)"),
        238: ("dismiss: true", "sent(p,false)"),
        249: ("收起异步提问", "disabled(p,config)"),
        253: ("关闭异步提问", "eligibility(p,mode,setup,question,open,workbench,fromProject)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(478, 495)]}
