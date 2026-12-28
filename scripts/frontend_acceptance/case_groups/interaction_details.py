"""Check each interaction_details case only on its own inputs and postconditions."""

SITES = {
    "decisions-approval": {
        93: ("option.chosen", "defaults(p,approval,emitted)"),
        191: ("details.waitFor", "direct(panel,request,windowWrites,i)"),
        242: ("request-preview", "toggle(p,how,true,preview,emitted)"),
        259: ("summary.innerText", "toggle(p,how,false,preview,emitted)"),
        371: ("selected.innerText", "draft(p,'saved',emitted)"),
        374: ("window.props.draft.choice", "draft(p,'focus',emitted)"),
        376: ("selected.innerText", "draft(p,'reduced',emitted)"),
        378: ("selected.count", "draft(p,'incomplete',emitted)"),
        380: ("selected.count", "draft(p,'changed',emitted)"),
    },
    "late-cards": {
        141: ("else assert.deepEqual", "card(p,request,emitted)"),
        147: ("同意本次", "compact(p,request,button,emitted)"),
        165: ("JSON.stringify(permissions", "original(p,net,perms)"),
        170: ("JSON.stringify(changed", "removed(p,net,perms,networkContext,permissions,changed,true)"),
        174: (
            "JSON.stringify(networkContext",
            "removed(p,net,perms,networkContext,permissions,changed,false)",
        ),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(300, 315), *range(851, 857)]}
