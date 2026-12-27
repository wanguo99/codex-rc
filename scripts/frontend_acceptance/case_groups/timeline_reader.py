SITES = {
    "reading-reader": {
        35: ("isOpen", "detail(summary,0)"),
        37: ("isOpen", "detail(summary,1)"),
        39: ("isOpen", "detail(summary,2)"),
        42: ("isOpen", "detail(summary,3)"),
        192: ("expected", "queue(p,kind,false)"),
        196: ("expected", "queue(p,kind,true)"),
        212: ("loaded", "bridge(p)"),
        239: ("seen", "entry(p)"),
        245: ("expired", "expired(p)"),
        250: ("selected", "denied(p)"),
        285: ("length", "busy(p)"),
    }
}

CASES = {
    *(f"W12-{n:03}" for n in [67, 68, *range(73, 76), 89, 93, 95, 100, *range(102, 107)]),
}
