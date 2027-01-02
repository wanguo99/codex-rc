"""Separate observed archived reader restrictions from successful menu reconciliation."""

SITES = {
    "probes-early-records": {
        73: (
            "关闭批量管理",
            "popup(mobile,check,popup,p,windowWrites,interactionWrites,lifecycleWrites,commandWrites)",
        ),
        286: ("lifecycleWrites", "history(mobile,form,panel,response,sent,commandWrites,lifecycleWrites)"),
        378: ("receipt-id", "blocked(mobile,action,p,reader,check,id,reads,lifecycleWrites,commandWrites)"),
        399: ("commandWrites", "settled(mobile,action,check,id,reads,lifecycleWrites,commandWrites)"),
    }
}
CASES = {f"W10-{n}" for n in (234, 235, 247, 248, *range(257, 269))}
