"""INT-065. Keep the 016 two-target guard with independent postconditions on 018 B/D."""

import replay
import review_016 as original
import review_016_detail as detail
from batch import require
from scripts.build.common import digest
from upload_018 import fixed

REGISTRY = "bb8898972ea328686448a5beb3900048d01b8db3f5ed536a2c4593a9056f3fd5"
NATIVE = "INT guard 1 0 0 0 unknown"
AFTER = """        import sys
        counts = [len(host.calls(method)) for method in ("turn/start", "turn/steer")
                  for host in (self.alpha, self.beta)]
        assert counts == [1, 0, 0, 0]
        print("INT guard", *counts, actual["state"], file=sys.stderr, flush=True)
        self.steps.append(action)"""


def prepare(src, scenarios, group):
    require(group in ("B", "D") and scenarios == ["clients", "reconcile"], "Reviewed B/D scenario only")
    folder = src / original.PREFIX
    for name in original.HASHES:
        path = folder / name
        if name == "registry_fixture.mjs":
            require(digest(path) == REGISTRY, "Review registry tracing")
            continue
        raw = detail.fixture(name, path.read_bytes(), group)
        if name == original.ENTRY + ".py":
            raw = original.change(raw.decode(), "        self.steps.append(action)", AFTER).encode()
        if raw != path.read_bytes():
            path.write_bytes(raw)


def assess(row, report):
    if row["case"] == "clients":
        return True
    expected = (
        original.CHECKS[:5]
        + detail.DETAIL
        + ["INT.guard.cleared"]
        + original.CHECKS[5:]
        + ["FE3.account.scope"]
    )
    return (
        row["case"] == "reconcile"
        and row["group"] in ("B", "D")
        and report.get("backend") == ("python" if row["group"] == "B" else "rust")
        and row["checks"] == expected
    )


def main():
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", choices=list("BD"), nargs="+", default=list("BD"))
    parser.add_argument(
        "--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium", "firefox", "webkit"]
    )
    parser.add_argument("--views", choices=["desktop", "touch"], nargs="+", default=["desktop", "touch"])
    args = parser.parse_args()
    fixed(args.pins)
    args.cases = ["reconcile"]
    return replay.run(args, cases=original.CASES, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
