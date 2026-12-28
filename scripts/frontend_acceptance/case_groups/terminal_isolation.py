"""Two-target isolation, blocked input and interrupted observations."""

SITES = {
    "proof-late-terminal": {
        26: ("active(input)", "tool(ctx,input,tick)"),
        30: ("el.inert", "dialog(ctx,profile,tick)"),
        65: ("状态未知", "inspection(ctx,inspect,socket,count)"),
    },
    "system-update": {
        249: ("el.inert", "update(ctx)"),
        252: ("binary", "restore(ctx)"),
    },
    "refresh-terminal-guards": {
        104: ("terminal-summary", "invalidate(terminal,ready,send,slot,tick,openSessionMenu)"),
    },
}
CASES = {"W23-014", "W23-015", "W23-080", "W23-082", "W23-084", "W23-100"}
