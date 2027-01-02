"""Compare navigation-time version invalidations on 018 A/B and 019 A without changing product assets."""

from argparse import ArgumentParser
from pathlib import Path
import socket

from batch import ROOT, require
from candidate_controls import bound
import navigation_019
import order_023
from order_023_seen_results import read
import replay
import replay_refresh
from scripts.build.common import digest

INPUT = "blank-immediate"
CONTROL = "held-revision"
LOCKS = {
    "018": (
        "6a8307a74bd44900a0c20c5c0cc4cd73",
        "9991ede4fcd2a1ff8175fb5d91ca54662adff7d3f4a083712e45896936c7ab85",
    ),
    "019": (
        "ff23fea8d6d2488abcb3e72a2455af0f",
        "ce0a12bf57504a7869d82be6422b74775e35dd3c741e11a790af4fcbef36635f",
    ),
}
TASKS = {"018": {"A": [INPUT, CONTROL], "B": [INPUT]}, "019": {"A": [INPUT]}}
SCRIPT = Path(__file__).with_suffix(".mjs")
SHA = "8b6ac44fbc00323f02c8f4f67418cb26d3096dc779c3d3a28ad47db0bb860a8b"


def source(matrix):
    batch = read(matrix / "versions.json")["batch"]
    [label] = [k for k, (identifier, _) in LOCKS.items() if identifier == batch]
    pins = ROOT / f"integration/batches/{label}.json"
    require(digest(pins) == LOCKS[label][1] and digest(SCRIPT) == SHA, "Unknown inputs")
    return label, pins


def instrument(text):
    marker = "async function observe(page) {"
    require(text.count(marker) == 1, "Unexpected navigation observer")
    return "import { observeReload } from './pending_reload.mjs'\n" + text.replace(
        marker, marker + "\n  await observeReload(page)"
    )


def install(src, scenarios, group):
    navigation_019.install(src, ["clients"], group)
    fixture = src / "scripts/frontend_acceptance/fe13_blank_pair.mjs"
    require(fixture.resolve() == fixture and fixture.stat().st_nlink == 1, "Need an isolated copy")
    require(scenarios in [["clients", INPUT], ["clients", INPUT, CONTROL]], "Unexpected navigation input")
    probe = fixture.with_name(SCRIPT.name)
    with probe.open("xb") as out:
        out.write(SCRIPT.read_bytes())
    require(digest(probe) == SHA, "Changed observer")
    fixture.write_text(instrument(fixture.read_text()))


def assess(row, report):
    return row["case"] == "clients" or (
        "INT-035.pending" in row["checks"] and replay_refresh.blank_result(INPUT, report, {"INT-035.pending"})
    )


def run(args, label, pins):
    require(
        {k for _, k in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Private network required",
    )
    args.groups, args.engines, args.views = [args.case], ["webkit"], ["desktop"]
    args.pins, args.explain = pins, False
    args.cases = TASKS[label][args.case]
    args.output /= args.case
    return replay.run(args, prepare_extra=install, cases={CONTROL: replay.paired.CASES[INPUT]}, assess=assess)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=["A", "B"], help="internal")
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    label, pins = source(args.matrix)
    if args.case:
        raise SystemExit(run(args, label, pins))
    launch = bound(order_023.launch, source=source, JOBS=TASKS[label], __file__=__file__)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers.resolve(strict=True)))
