"""INT-040 Firefox. Release a real H052 for beta and H080 for alpha after the first recovery GET."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import socket

from batch import require
from candidate_controls import bound
import order_023
import rank_read_origin as driver
from scripts.build.common import digest

PIN = "ec878347df9038cf2afe6a1bdf843839483f95b8e48570af65c7765593044d1c"


def variant():
    require(digest(driver.PROBE) == PIN, "Review the history probe")
    text = driver.PROBE.read_text()
    edits = (
        (r"/threads(?:\?|$)/", r"/(?:active-threads|threads)(?:\?|$)/"),
        (
            "      const response = await route.fetch",
            """      const side = targets.indexOf(decodeURIComponent(id.split('/').at(-2)))
      if (side !== (id.endsWith('/active-threads') ? 0 : 1)) return route.fallback()
      const response = await route.fetch""",
        ),
    )
    for key, replacement in edits:
        require(text.count(key) == 1, "Changed observation boundary")
        text = text.replace(key, replacement)
    return text.encode()


def inject(src, cases, group, mode):
    require(mode == "active", "Only the Firefox split control")
    driver.instrument(src, cases, group, "held")
    file = src / "scripts/frontend_acceptance" / driver.PROBE.name
    require(
        digest(file) == PIN and file.stat().st_nlink == 1 and file.resolve() == file, "Expected private copy"
    )
    file.write_bytes(variant())


def signature():
    return dict(launcher=digest(Path(__file__)), probe=sha256(variant()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=["active"], help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.case:
        require(
            args.output == Path("/r") and {n for _, n in socket.if_nameindex()} == {"lo"},
            "Use isolated launcher",
        )
        with (args.output / "active.json").open("x") as stream:
            json.dump(signature(), stream)
        raise SystemExit(bound(driver.run, ENGINES=["firefox"], instrument=inject)(args))
    launch = bound(order_023.launch, __file__=__file__, JOBS={"active": True}, source=driver.source)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
