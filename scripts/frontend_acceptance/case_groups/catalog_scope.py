"""Keep the unaffected workspace intact when a target or in-flight refresh loses access."""

SITES = {
    "proof-early-catalog": {
        26: ("扫描活动会话", "empty(p,scan(p),westReads())"),
        94: (")", "rescan(workbench,fixed,more,scan,pageOf)"),
    },
    "paths/paths-early-catalog": {
        137: ("最近消息", "denied('removed',endpoint,code,p,sessionRow,commandWrites,lifecycleWrites,input)"),
        140: ("东侧未发送", "denied('east',endpoint,code,p,sessionRow,commandWrites,lifecycleWrites,input)"),
        149: (
            "lifecycleWrites",
            "denied('west',endpoint,code,p,sessionRow,commandWrites,lifecycleWrites,input)",
        ),
    },
    "refresh-order": {205: ("})", "queue(p)")},
}
CASES = {f"W08-{n:03}" for n in (4, 30, 33, 34, 39)}
