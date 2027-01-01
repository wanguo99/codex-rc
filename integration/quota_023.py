"""INT-060 B on 023. Separate original Firefox time limit from the reconnect observation."""

import argparse
from pathlib import Path
import json
import socket
from types import SimpleNamespace

from batch import read_pins, require
from candidate_controls import bound
import navigation_019 as history
import order_023 as launcher
import receipt_023 as current
import replay
import replay_evidence as reader
import replay_refresh
import replay_trace

CASES = ("nav-cut", "nav-disconnect")
FIXTURES = history.FIXTURES | {"mjs": "d9a351338af07320708937a8c0855d5c9d449b052493f9a848cf041e28d2624e"}


def prepare(src, cases, group):
    require(group == "B" and cases == ["clients", *CASES], "Unexpected navigation selection")
    bound(history.install, FIXTURES=FIXTURES)(src, cases, group)
    for name in launcher.waits.SOURCES:
        path = src / launcher.waits.script(name)
        require(path.resolve() == path and path.stat().st_nlink == 1, "Expected an independent test copy")
        launcher.waits.fixture(path.read_text(), name, "normal")


def run(args):
    require(
        {name for _, name in socket.if_nameindex()} == {"lo"} and args.output == Path("/r"),
        "Use isolated launcher",
    )
    launcher.source(args.matrix)
    args.output /= args.case
    args.pins, args.explain = launcher.CONFIG, False
    args.groups, args.views, args.engines = ["B"], ["desktop", "touch"], ["firefox"]
    args.cases = list(CASES)
    install = bound(replay_trace.install, REGISTRY=launcher.waits.registry("normal"))
    trace = SimpleNamespace(**(vars(replay_trace) | dict(install=install)))
    return bound(replay.run, replay_trace=trace)(
        args, prepare_extra=prepare, select_goals=None, cases=history.CASES, assess=history.assess
    )


def read(args):
    current.output(current.DOC / "matrix.json", current.attest(args.matrix), False)
    files = reader.render(read_pins(launcher.CONFIG), args.matrix, [args.output / "firefox"])
    folder = current.DOC / "quota"
    if args.export:
        folder.mkdir(mode=0o700)
        for name, body in files.items():
            with (folder / name).open("x") as out:
                out.write(body)
    reader.check_archive(folder, files)
    rows = list(map(json.loads, files["paired.jsonl"].splitlines()))
    require(
        [(r["group"], r["case"], r["engine"], r["view"]) for r in rows]
        == [("B", case, "firefox", view) for case in ("clients", *CASES) for view in ("desktop", "touch")],
        "Incomplete group",
    )
    for row in rows:
        print(row["case"], row["view"], row["state"])
    return int(any(row["state"] != "passed" for row in rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--case", choices=("firefox",), help=argparse.SUPPRESS)
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.output = args.output.absolute()
    require(not args.export or args.read, "Export needs a completed run")
    # Keep changes to the navigation reader confined to this CLI process.
    replay_refresh.BATCHES = {current.ID}
    if args.case:
        raise SystemExit(run(args))
    if args.read:
        raise SystemExit(read(args))
    launch = bound(launcher.launch, __file__=__file__, JOBS={"firefox": None})
    raise SystemExit(launch(args.matrix, args.output, args.browsers.resolve(strict=True)))
