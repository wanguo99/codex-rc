SITES = {
    "late-plans": {
        47: ("counts", "observe(p)"),
        53: ("子智能体", "children(p)"),
        57: ("任务目标", "goal(p,assets)"),
        62: ("assets", "plan(p,assets)"),
        66: ("assets", "release(workbench,prepare)"),
    }
}

CASES = {
    *(f"W19-{n:03}" for n in [449, *range(451, 454), 459, 461, 462, 467, 468, *range(789, 794), 795]),
}
