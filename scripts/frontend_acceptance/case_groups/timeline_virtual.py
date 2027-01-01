SITES = {
    "reading-motion": {
        224: ("turn-placeholder", "blocks(p,blocks)"),
        243: ("turn-placeholder", "fallback(p,blocks)"),
        259: ("aria-checked", "long(p,live)"),
        307: ("target.isVisible", "focused(row,target)"),
        318: ("target.isVisible", "copy(row,target)"),
        325: ("visibilityMargin", "hidden(row,before)"),
        329: ("longer", "changed(row,before)"),
        334: ("height()", "narrow(row,longer)"),
        336: ("target.isVisible", "shown(row,target)"),
        430: ("protectedKeys", "pins(p,protectedKeys)"),
        447: ("matched", "expanded(p)"),
        488: ("})", "trimmed(p,info)"),
    },
    "mid-reader": {317: ("])", "cleanup(p,records)")},
}

CASES = {
    *(f"W12-{n:03}" for n in [150, 151, 153, 154, *range(156, 162), 163, *range(168, 179), 254, 255]),
}
