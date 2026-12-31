"""INT-024. Keep the directory loop and timing assertions after the INT-036 model filter."""

from batch import ROOT, read_pins, require
import replay
from scripts.build.common import digest

CHECKS = {
    "W10-011",
    "W10-020",
    "W10-019",
    "W10-022",
    "W11-021",
    "W11-024",
    "W11-042",
    "W11-044",
    "W11-035",
    "W11-037",
    "W11-038",
    "W11-078",
    "W11-036",
    "W11-047",
    "FE3.account.scope",
    "FE11.creation.native",
}
ORIGINAL = """catalog.items.length === 2 &&
        catalog.items.some((x) => x.model === '')"""
CURRENT = """catalog.items.length === 1 &&
        catalog.items[0].model === 'valid-choice' &&
        catalog.items[0].displayName === 'Fixture choice' &&
        !actual.headers()['x-rc-stub']"""
CASES = {"filtered-paths": replay.paired.CASES["creation-paths"]}


def install(src, cases, group):
    require(set(cases) == {"clients", "filtered-paths"}, "Run separately from original")
    page = src / "scripts/frontend_acceptance/common_paths_pair.mjs"
    require(
        digest(page) == "b571b6d457adfd35d6769523d01cd9146729c819045936b70ab525dd5ba11b8a"
        and digest(page.with_suffix(".py"))
        == "f0e9c3fecbd14d565dbca7e3552c4e04a88f67b08a2a80500062a57a00a795a6",
        "Review model fixtures",
    )
    text = page.read_text()
    require(text.count(ORIGINAL) == 1, "Ambiguous model filter")
    page.write_text(text.replace(ORIGINAL, CURRENT))


def assess(row, report):
    if row["case"] == "clients":
        return True
    ids = row["checks"]
    more = "W11-040" if row["view"] == "touch" else "W11-039"
    return (
        CHECKS | {more} <= set(ids)
        and len(ids) == len(set(ids))
        and all(not x.endswith((".different", ".blocked", ".cursorMismatch")) for x in ids)
    )


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", nargs="+", choices=list("ABCD"), required=True)
    cli.add_argument("--engines", nargs="+", choices=replay.paired.ENGINES, default=["chromium"])
    cli.add_argument("--views", nargs="+", choices=["desktop", "touch"], default=["desktop", "touch"])
    args = cli.parse_args()
    args.cases = list(CASES)
    pins = read_pins(args.pins)
    require(
        any(pins == read_pins(ROOT / f"integration/batches/{n}.json") for n in ("018", "019")),
        "Unexpected candidate",
    )
    raise SystemExit(replay.run(args, cases=CASES, prepare_extra=install, assess=assess))
