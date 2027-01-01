"""INT-040 Chromium control. Compare the late H080 while the page has just one WSS marker."""

import argparse
import json
from pathlib import Path

from candidate_controls import bound
import order_023
import rank_read_origin as driver
from scripts.build.common import digest

EXTRA = Path(__file__).with_suffix(".mjs")


def inject(src, cases, group, mode):
    driver.require(mode == "marker", "Unexpected control")
    driver.instrument(src, cases, group, "held")
    folder = src / "scripts/frontend_acceptance"
    path = folder / "catalog_receipts_pair.mjs"
    text = path.read_text()
    driver.require(text.count(driver.PROBE.name) == 1, "Unknown import")
    path.write_text(text.replace(driver.PROBE.name, EXTRA.name))
    with (folder / EXTRA.name).open("xb") as stream:
        stream.write(EXTRA.read_bytes())


def marker():
    return dict(launcher=digest(Path(__file__)), extra=digest(EXTRA))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=["marker"], help=argparse.SUPPRESS)
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.case:
        driver.require(
            args.output == Path("/r") and {name for _, name in driver.socket.if_nameindex()} == {"lo"},
            "Use isolated launcher",
        )
        with (args.output / "marker.json").open("x") as stream:
            json.dump(marker(), stream)
        raise SystemExit(bound(driver.run, ENGINES=["chromium"], instrument=inject)(args))
    launch = bound(order_023.launch, __file__=__file__, JOBS={"marker": True}, source=driver.source)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
