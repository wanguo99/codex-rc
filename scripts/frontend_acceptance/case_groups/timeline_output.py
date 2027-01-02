SITES = {
    "reading-motion": {261: ("gone(live)", "pins(p,live)")},
    "render-output": {
        50: ("旧输出完整版", "follow(p,item)"),
        135: ("])", "eligible(p)"),
        143: ("maxReads", "completed(p)"),
        160: ("])", "retained(p,item,preview,patch)"),
        190: ("过期结果", "aborted(p)"),
        239: ("pages", "segments(p,item)"),
        287: ("title", "duration(p,patch,complete,result)"),
        289: ("Worked", "zero(result)"),
        300: ("result.count", "invalid(result,fields)"),
    },
}

CASES = {
    *(f"W14-{n:03}" for n in [32, *range(58, 63), 64, 67, 70, 73, 74, *range(76, 79), 151, *range(154, 160)]),
}
