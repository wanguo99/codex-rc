"""INT-065 negative control. Keep a server refusal separate from the browser-only H068 copy."""

from hashlib import sha256

from batch import require
import replay
from upload_018 import fixed


CASES = ("delivery-retry-pointer", "delivery-retry-replaced")
FIXTURES = (
    "fe11_delivery_pair.py",
    "fe11_delivery_pair.mjs",
    "delivery_retry_pair.py",
    "delivery_retry_pair.mjs",
    "delivery_preflight_pair.mjs",
    "delivery_fixture.mjs",
    "delivery_pair.py",
    "delivery_turn_pair.py",
)
BUNDLE = "3c389f6f8e6b54100defc92a5e72753f2cf8e862cd9c1a4d91eb3ba443b73ef8"


def prepare(src, scenarios, group):
    require(group in ("B", "D") and scenarios == ["clients", *CASES], "Require both rejection outcomes")
    folder = src / "scripts/frontend_acceptance"
    require(
        sha256(b"".join((folder / name).read_bytes() for name in FIXTURES)).hexdigest() == BUNDLE,
        "Review retry controls",
    )


def assess(row, report):
    if row["case"] == "clients":
        return True
    if row["case"] not in CASES or row["group"] not in ("B", "D"):
        return False
    if report.get("backend") != ("python" if row["group"] == "B" else "rust"):
        return False
    if row["case"] == CASES[0]:
        mode = "W17-159" if row["view"] == "touch" else "W17-157"
        result = [mode, "W17-165", "FE11.delivery.serial", "FE11.delivery.retry"]
    else:
        result = ["W17-163", "FE11.delivery.serial"]
    return row["checks"] == ["W17-075", *result, "FE3.account.scope", "FE11.delivery.native"]


def main():
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", choices=list("BD"), nargs="+", default=list("BD"))
    cli.add_argument("--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium"])
    cli.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    args = cli.parse_args()
    fixed(args.pins)
    args.cases = list(CASES)
    return replay.run(args, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
