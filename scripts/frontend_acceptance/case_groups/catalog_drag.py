"""Measure each cancellation reason, gesture boundary and rejected pending write."""

SITES = {
    "preferences": {
        157: ("inputValue", "move(key,ctx,sort(p))"),
        223: ("ctx.sessionOrderWrites", "cancel(reason,ctx,ghost,list)"),
        271: ("records", "reset(records)"),
    },
    "proof-early-organization": {
        470: ("click 1", "expired(p,ghost)"),
        520: ("proof.changes", "edges(proof)"),
    },
    "refresh-order": {
        103: ("})", "sameId(outcomes.ok)"),
        136: (")", "conflict(mode,result)"),
        205: ("})", "edit(result)"),
        280: ("results.temporary", "peers(results)"),
    },
}
CASES = {f"W09-{n:03}" for n in (107, 114, 115, *range(118, 126), 161, 199, 219, 220, 224, 239, 241, 251)}
