SITES = {
    "render-markup": {
        74: ("external", "structure(p,root,external)"),
        109: ("highlights", "language(block,lang,sources,aliases,highlights)"),
        124: (")", "length(blocks)"),
        131: (")", "stream(p,blocks,patch,watchClipboard,fence)"),
        146: ("copies", "copied(p,buttons)"),
        159: ("])", "failed(p,buttons)"),
        161: ("allInnerTexts", "expired(buttons)"),
        185: (")", "literal(p,literal)"),
        190: ("batch", "math(p,batch)"),
        196: ("data-rendered", "fallback(p)"),
        211: ("math", "missing(p,attempted)"),
    }
}

CASES = {
    *(
        f"W13-{n:03}"
        for n in [38, *range(44, 53), *range(54, 62), *range(63, 79), *range(91, 95), 96, 97, 100, 101]
    ),
}
