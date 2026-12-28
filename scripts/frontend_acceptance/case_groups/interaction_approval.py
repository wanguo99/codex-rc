"""Check each interaction_approval case only on its own inputs and postconditions."""

SITES = {
    "decisions-approval": {
        191: ("await details.waitFor()", "inspect(panel,request)"),
        207: ("assert.equal(commandWrites.length, 0)", "receipt(request,result,commandWrites)"),
        209: ("new Set(windowWrites.map", "layout(ctx,kinds[4],tick,workbench)"),
        232: ("getByText(request.title", "source(p)"),
        247: ("request.diff", "fields(content,request)"),
        264: ("summary.click()", "longText(content,long)"),
        273: ("8192)", "bounded(content)"),
        284: ("option.chosen", "incomplete(p,reason,kinds[0])"),
        356: ("results.broad", "tones(p,kinds,mount,patch)"),
    },
    "proof-late-decisions": {
        51: ("approval.command", "command(details,approval)"),
        66: ("命令完整内容", "toolDetails(p,tool)"),
        96: ("])", "summaries(p,actual,tool)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(27, 71), *range(861, 865)]}
