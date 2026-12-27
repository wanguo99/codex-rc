"""Serial and mobile actions, in-flight markers, old grants and later confirmations."""

SITES = {
    "delivery-scope": {
        16: ("stop.waitFor", "tap(text,stop,input,commandWrites)"),
        27: ("停止当前任务", "phone(modal,commandWrites)"),
        30: ("commandWrites", "cancel(modal,stop,commandWrites)"),
        38: ("fixture-active", "confirm(modal,stop,commandWrites)"),
        89: ("composer-stop", "chat(p,commandWrites)"),
        102: ("核对操作", "blocked(p,commandWrites)"),
        107: ("确认停止", "ignored(p,commandWrites)"),
        114: ("operationId", "enter(commandWrites)"),
        144: (")", "versions(commandWrites,revised)"),
    },
    "proof-mid-delivery": {
        92: ("style(marker)", "sending(p,marker,send,style)"),
        110: ("aria-busy", "wait(awaiting,send,style,commandRecords)"),
        135: ("重新发送", "key(p,first,reviewed,record,commandWrites)"),
        142: ("bubble.isVisible", "resolved(second,record,bubble,reviewed,commandWrites)"),
    },
    "delivery-retire": {
        81: ("commandWrites", "lost(p,code,text,commandWrites)"),
        111: ("发送失败", "hold(p,loads,commandWrites)"),
    },
    "mid-input": {
        217: ("历史输入", "selected(stop,input,commandWrites)"),
        294: ("states.after", "late(states)"),
    },
    "probes-mid-upload": {
        55: ("aria-busy", "pending(method,p,upload,commandWrites)"),
        73: ("commandWrites", "delivered(method,upload,input,commandWrites,oneFile)"),
    },
    "probes-mid-dialogs": {47: ("发送失败", "retry(p,box,input,note,commandWrites)")},
}
CASES = {
    f"W17-{n:03}"
    for n in (
        22,
        24,
        61,
        125,
        128,
        129,
        130,
        139,
        140,
        143,
        144,
        165,
        169,
        171,
        173,
        177,
        198,
        207,
        208,
        212,
        213,
        *range(216, 222),
    )
}
