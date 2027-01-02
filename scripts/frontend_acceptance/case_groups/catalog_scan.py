"""Verify the query and the destination of the user's refresh, page or empty-state action."""

SITES = {
    "proof-mid-directories": {94: ("暂无常用目录", "recentEmpty(p,more,browse,confirm)")},
    "catalog": {
        33: ("params = []", "record(p)"),
        65: ("params.slice", "first(p)"),
        70: ("你的远程工作台", "record(p)"),
        74: ("scanWrites.sort", "scan(p,api,scanWrites)"),
        79: ("scanWrites.slice", "limited(p,api,scanWrites,deviceFilter)"),
        103: ("没有匹配的会话", "record(p)"),
        104: ("刷新历史", "archive(p,scanWrites,false)"),
        105: ("扫描活动会话", "archive(p,scanWrites,true)"),
        130: ("touchcancel", "pull(p,scanWrites,'cancel')"),
        131: ("pull(100)", "pull(p,scanWrites,'short')"),
        144: ("scanWrites.length", "pull(p,scanWrites,'scrolled')"),
        281: ("reads, 1", "pageEnd(options,reads,sessionRow('历史项目'))"),
    },
    "probes-early-records": {
        34: ("scan.waitFor", "empty(p,empty,true,commandWrites,lifecycleWrites)"),
        44: ("lifecycleWrites", "empty(p,empty,false,commandWrites,lifecycleWrites)"),
    },
}
CASES = {f"W08-{n:03}" for n in (14, 42, 43, 44, 46, 51, 52, 53, 60, 61, 123)} | {"W11-026"}
