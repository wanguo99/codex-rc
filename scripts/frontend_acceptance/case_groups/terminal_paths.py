"""Desktop resume focus, hidden status, review scroll and read-only inspection paths."""

SITES = {
    "paths/paths-late-remark": {
        58: ("恢复会话", "clipboard(ctx)"),
        72: ("binary", "away(ctx,resume)"),
        82: ("inputValue", "returned(ctx,resume)"),
        105: ("panel.count", "hidden(ctx,summary,ws)"),
    },
    "paths/paths-late-selection": {
        215: ("原样发送", "preview(ctx,preview,content)"),
        282: ("binary", "scroll(list,openFrames(),binary,before,inspected())"),
    },
    "refresh-terminal-menu": {
        55: (")", "key(ctx,report,i,key)"),
        62: ("messages.length", "editing(ctx,report,i)"),
        75: (")", "latest(ctx,report,i,label)"),
        103: (")", "action(ctx,action)"),
        121: (")", "restricted(ctx,report)"),
        149: (")", "local(ctx,report)"),
        158: ("openFrames", "finished(ended,terminal,selectMenu,observed,slot,send,by,tick)"),
    },
    "refresh-terminal-guards": {
        79: (")", "copy(summary,sockets)"),
        104: ("terminal-summary", "ended(ctx,menu)"),
    },
}
CASES = {f"W23-{n:03}" for n in (193, *range(357, 361), *range(365, 372), 373, 374, 376, 377)}
