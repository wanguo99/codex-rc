"""Explicit outcome and side-effect probes for local records, readback and manual confirmation."""

SITES = {
    "operation-journal": {
        66: ("recent[0]", "journal(p,result)"),
        96: ("remaining", "batch(result)"),
        162: ("writes, 4", "review(verify,(prior,next)=>{before=prior;after=next},()=>[reads,writes])"),
        219: ("result, [0", "timers(p,result)"),
    },
    "history-review": {
        291: ("review.isEnabled", "failed(p,review,rows,id)"),
        305: ("active(input)", "reverse(input,close)"),
        307: ("active(close)", "forward(input,close)"),
    },
}
CASES = {
    f"W21-{n:03}"
    for n in (*range(62, 73), 76, 77, 84, 85, 86, 90, 91, 92, 94, 95, 105, 106, 108, 109, 110, 111, 113)
}
