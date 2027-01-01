SITES = {
    "late-sync": {
        44: ("report.slice", "binding(report)"),
        133: (")", "cleanup(results,p)"),
        263: ("])", "summaries(p,results)"),
    }
}

CASES = {
    *(f"W22-{n:03}" for n in [*range(181, 206)]),
}
