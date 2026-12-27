SITES = {
    "reading-reader": {531: ("result.log", "delivery(result)")},
    "mid-reader": {97: ("current", "gates(p,states)")},
    "sync-workspace": {200: ("commandWrites", "ticks(first,second,commandWrites)")},
}

CASES = {
    *(f"W12-{n:03}" for n in [*range(239, 244), 246, 247]),
}
