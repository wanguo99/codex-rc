"""Individual file validation, image conversion and selection retirement results."""

SITES = {
    "uploads-processing": {
        58: ("result.large", "text(p,result,content)"),
        95: ("info.zero", "budget(info,limit)"),
        141: ("observed[3]", "images(info)"),
        214: ("info.peak", "compress(info)"),
        281: ("out.size", "failed(out)"),
    }
}
CASES = {
    f"W16-{n:03}" for n in (12, 13, 39, 40, 43, 44, 45, 46, 47, *range(49, 58), *range(60, 73), 74, 75, 76)
}
