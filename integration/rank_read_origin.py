"""INT-040. Audit the read stacks of the unchanged desktop mutations on 018 C and 019 C."""

import argparse
import json
from pathlib import Path
import socket

from batch import ROOT, require
from candidate_controls import bound
import current_order
import order_023
import paired
import replay
from scripts.build.common import digest

LOCKS = {
    "6a8307a74bd44900a0c20c5c0cc4cd73": (
        "018",
        "9991ede4fcd2a1ff8175fb5d91ca54662adff7d3f4a083712e45896936c7ab85",
    ),
    "ff23fea8d6d2488abcb3e72a2455af0f": (
        "019",
        "ce0a12bf57504a7869d82be6422b74775e35dd3c741e11a790af4fcbef36635f",
    ),
}
PROBE = Path(__file__).with_suffix(".mjs")
MODES = ("natural", "held")
ENGINES = ["chromium", "firefox"]


def source(matrix):
    batch = json.loads((matrix / "versions.json").read_bytes())["batch"]
    number, expected = LOCKS[batch]
    config = ROOT / f"integration/batches/{number}.json"
    require(
        digest(config) == expected and digest(Path(current_order.__file__)) == order_023.ORDER,
        "Review changed ranks input",
    )
    return config


def instrument(src, cases, group, mode):
    require(group == "C" and cases == ["clients", "ranks-reads"] and mode in MODES, "Wrong ranks input")
    paired.select_goals(src, cases, group)
    folder = src / "scripts/frontend_acceptance"
    path = folder / "catalog_receipts_pair.mjs"
    original = path.read_text()
    require("INT.ranks.reads." in original, "Original read counts missing")
    edits = [
        (
            "async function run(page, writes, activate) {",
            "async function run(page, writes, activate, note) {",
        ),
        ("    beta = id('beta')", "    beta = id('beta')\n  note(beta, alpha)"),
        (
            "await pair(() => fixture(narrow, run))",
            "await pair(() => fixture(narrow, (page, ...args) => watch(page, run, args, "
            + json.dumps(mode == "held")
            + ")))",
        ),
    ]
    for key, value in edits:
        require(original.count(key) == 1, "Changed receipt fixture")
        original = original.replace(key, value)
    path.write_text("import { watch } from './rank_read_origin.mjs'\n" + original)
    with (folder / PROBE.name).open("xb") as dest:
        dest.write(PROBE.read_bytes())


def run(args):
    require(
        {name for _, name in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Use isolated launcher",
    )
    args.pins = source(args.matrix)
    args.explain = False
    args.output /= args.case
    args.groups, args.cases = ["C"], ["ranks-reads"]
    args.views, args.engines = ["desktop"], ENGINES

    def observe(src, cases, group):
        instrument(src, cases, group, args.case)

    with (args.output.parent / "observer.json").open("x") as stream:
        json.dump({"driver": digest(Path(__file__)), "probe": digest(PROBE), "mode": args.case}, stream)
    return replay.run(args, select_goals=observe)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    param = cli.add_mutually_exclusive_group()
    param.add_argument("--case", choices=MODES, help=argparse.SUPPRESS)
    param.add_argument("--mode", choices=MODES, default="natural")
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.case:
        raise SystemExit(run(args))
    launcher = bound(order_023.launch, __file__=__file__, JOBS={args.mode: True}, source=source)
    raise SystemExit(launcher(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
