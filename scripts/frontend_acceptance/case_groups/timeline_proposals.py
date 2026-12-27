SITES = {
    "render-markup": {
        333: ("check(latest", "rich(p,latest,0)"),
        336: ("check(latest", "rich(p,latest,1)"),
        340: ("check(adopted", "rich(p,adopted,2)"),
        353: ("已采用", 'rich(p,p.locator("details"),3)'),
    },
    "proof-mid-render": {
        107: ("copies", "code(p,area,tag)"),
        113: (")", "tsv(p,tag)"),
        118: ("count", "snapshot(table,tag)"),
        127: ("thumbnail", "source(area,tag,source,thumbnail)"),
        130: ("copies", "copied(p,tag)"),
        133: ("thumbnail", "preview(area,tag,thumbnail)"),
        138: ("svg", "expanded(reader,tag,opener===thumbnail)"),
        141: ("active", "closed(reader,opener,area,tag)"),
    },
}

CASES = {
    *(f"W13-{n:03}" for n in [*range(39, 43), *range(79, 91), *range(155, 170), *range(179, 182), 184]),
}
