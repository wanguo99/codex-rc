"""Distinguish active control, mobile history state and the chosen recovery path."""

SITES = {
    "directories": {
        58: ("active(close)", "opened(dialog,close)"),
        75: ("active(confirm)", "reverse(close,confirm)"),
        78: ("active(close)", "forward(close,confirm)"),
        100: ("selected.count", "reopened(way,search,selected,calls,lifecycleWrites)"),
    },
    "mid-navigation": {
        94: ("新建目录", "recover(p,name)"),
        96: ("reads.length", "retry(p)"),
        114: ("reads.length", "dots(p, hidden)"),
    },
    "paths/paths-early-remark": {
        277: ("lifecycleWrites", "historyForward(p,picker,dialog,reads,lifecycleWrites)"),
    },
}
CASES = {f"W11-{n:03}" for n in (2, 5, 6, 7, 64, 65, 76, 98, 99, 100, 101, 102, 107)}
