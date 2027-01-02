"""Use the reviewed native 018 subscription checks, retaining FE10 input ordering in current_catalog."""

import current_catalog as catalog
from batch import ROOT, read_pins, require
import replay
from scripts.build.common import digest

FILES = {
    "catalog_watch_pair.py": "393ddd247618223172cdd4a7d76e29ca1719cde39544cc5b76cb7f8429ba5981",
    "catalog_watch_pair.mjs": "76349ef785b39d438af46dd3c6e5d8da662d7bf57a308ca32a7ebe158f440b40",
    "catalog_backoff_pair.py": "8297a9a3705892041b279e32f5e34ea633ae51eff03681c8d5349cfc9b38e799",
    "catalog_backoff_pair.mjs": "2fe372e4cb0a4ef5c9af68e0f8f1fecac2481b7bead364c4694214ccd3853b41",
}
CASES = {"subscription-" + k: replay.paired.CASES["legacy-discovery-" + k] for k in ("watch", "backoff")}


def install(src, cases, group):
    require(set(cases) <= {"clients", *CASES}, "Run independently")
    for name, sha in FILES.items():
        require(digest(src / catalog.PAIRS / name) == sha, "Review new subscription input")


def assess(row, report):
    case = row["case"]
    return case == "clients" or (
        case in CASES and catalog.check_catalog(case.replace("subscription-", "catalog-"), row["checks"])
    )


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", nargs="+", choices=list("ABCD"), required=True)
    cli.add_argument("--engines", nargs="+", choices=replay.paired.ENGINES, default=["chromium"])
    cli.add_argument("--views", nargs="+", choices=["desktop", "touch"], default=["desktop", "touch"])
    args = cli.parse_args()
    args.cases = list(CASES)
    require(read_pins(args.pins) == read_pins(ROOT / "integration/batches/018.json"), "Expected 018")
    raise SystemExit(replay.run(args, cases=CASES, prepare_extra=install, assess=assess))
