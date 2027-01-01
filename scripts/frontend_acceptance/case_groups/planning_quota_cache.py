SITES = {
    "usage-quota": {
        275: ("result.cleared", "cache(p,result,limits)"),
        311: ("])", "restored(snapshots,limits)"),
        317: ("open", "watch(p)"),
        320: ("当前额度", "depleted(p,commandWrites)"),
        330: ("visible(text)", "recovery(p,status,commandWrites)"),
    }
}

CASES = {
    *(f"W20-{n:03}" for n in [56, 57, *range(59, 66), 67, 68, *range(124, 128)]),
}
