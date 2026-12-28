SITES = {
    "late-plans": {
        189: ("创建并开始", "hidden(p,reason)"),
        191: ("预览中的修改", "recovered(p,reason)"),
        212: ("inputValue", "discarded(p,reason)"),
        239: ("summary.count", "deleted(p,reason)"),
    }
}

CASES = {
    *(f"W19-{n:03}" for n in [*range(472, 479), 481, 482]),
}
