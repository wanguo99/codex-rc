"""Replay the new INT-003 check on fixed 020 assets. No product file may change."""

from hashlib import sha256

from batch import FE, ROOT, git, read_pins, require
import replay
from scripts.build.common import digest

PINS = ROOT / "integration/batches/020.json"
HANDOFF = "16de3677d4dae2ce3bbc9ef6bafa22205b7deb79"
PATH = "scripts/frontend_acceptance/fe13_paging_pair.mjs"
BEFORE = "abc2cb29d9b0a584483d43118a3bea11712f6348393dc7d8ebdb80f34cfc053b"
AFTER = "87d18dafc469aabebeff6f8c2093a50683368ba9a775d4b25a13124daeab3126"
SERVICE = "acfe31583d93b4d7d31ad544076cce0db55b10ff06be9057f740837822d2e847"
STEPS = [
    "FE13.paging.first",
    "FE13.paging.late",
    "FE13.R52.notice",
    "W08-119",
    "W08-120",
    "FE3.account.scope",
]


def install(src, cases, group):
    require(
        group in {"B", "D"} and set(cases) == {"clients", "history"} and not (src / ".git").exists(),
        "Use the isolated new Web",
    )
    path = src / PATH
    require(digest(path) == BEFORE and digest(path.with_suffix(".py")) == SERVICE, "Changed fixture")
    delta = git(ROOT, "diff", "--name-only", read_pins(PINS)[FE], HANDOFF).decode().splitlines()
    require(
        PATH in delta
        and all(n == PATH or n.startswith(("rust-frontend/tests/", "docs/progress/")) for n in delta),
        "New product candidate needed",
    )
    data = git(ROOT, "show", HANDOFF + ":" + PATH)
    require(sha256(data).hexdigest() == AFTER, "Unreviewed fixture")
    path.write_bytes(data)


def assess(row, _):
    return row["case"] == "clients" or (row["case"] == "history" and row["checks"] == STEPS)


if __name__ == "__main__":
    args = replay.parser(__doc__).parse_args()
    require(read_pins(args.pins) == read_pins(PINS), "Expected 020")
    args.groups = ["B", "D"]
    args.engines = ["chromium", "firefox", "webkit"]
    args.views = ["desktop", "touch"]
    args.cases = ["history"]
    raise SystemExit(replay.run(args, prepare_extra=install, assess=assess))
