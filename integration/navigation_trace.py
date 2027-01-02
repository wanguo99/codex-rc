"""Observe only endpoint counts in an isolated copy of the FE13 cancelled-navigation probe."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from batch import ROOT, FE, git, require
import blank_012 as blank
from candidate_controls import bound
import navigation_013 as newer
import navigation_delays as delays
import navigation_recovery as recovery
from navigation_review import VIEWS, attempts, source_inputs
import paired
from scripts.build.common import digest

FILE = "fe13_blank_pair.mjs"
HOOK = Path(__file__).with_suffix(".mjs")
EXTRA = {"trace_navigation", "trace_cancelled"} | {
    "trace_" + name + "_" + k
    for name in ("control", "operations", "targets", "limits")
    for k in ("requested", "responded", "ok", "failed", "earlierResponse", "earlierFailure")
}


def observe(raw, expected):
    require(sha256(raw).hexdigest() == expected, "Unknown fixture bytes")
    text = raw.decode()
    sites = [
        "  page.on('request', collect)\n  try {\n    const pending = urls.map",
        "    cancelling = false\n    page.off('request', collect)",
    ]
    require(all(text.count(k) == 1 for k in sites), "Review timing sites")
    return (
        text.replace(sites[0], sites[0].replace("\n  try {", "\n" + HOOK.read_text() + "  try {"))
        .replace(
            sites[1],
            sites[1]
            + """
    page.off('request', issued)
    page.off('response', returned)
    page.off('requestfailed', stopped)""",
        )
        .encode()
    )


def observations(*args):
    driver = SimpleNamespace(NAMES=blank.NAMES | EXTRA, ERROR=blank.ERROR)
    row = bound(delays.observations, blank=driver)(*args)
    events = row["events"]
    if events.keys() & EXTRA:
        require(EXTRA <= events.keys(), "Partial trace")
        for name in ("control", "operations", "targets", "limits"):
            prefix = "trace_" + name + "_"
            require(
                events[prefix + "ok"] <= events[prefix + "responded"] <= events[prefix + "requested"],
                "Unexpected response count",
            )
    return row


def launch(number):
    selected = blank if number == "012" else newer
    projection = recovery.projection if number == "012" else bound(recovery.projection, reviewed=newer.inputs)
    original = selected.DRIVERS[FILE]
    pins, _ = recovery.reviewed(number)
    raw = git(ROOT, "show", pins[FE] + ":" + blank.PREFIX + FILE)
    instrument = observe(raw, original)

    def prepare(*args):
        src, env = paired.prepare(*args)
        path = src / blank.PREFIX / FILE
        require(path.read_bytes() == raw and not (src / ".git").exists(), "Instrument a private copy only")
        path.write_bytes(instrument)
        return src, env

    copy = SimpleNamespace(**(vars(paired) | dict(prepare=prepare)))
    run = bound(
        blank.main,
        CASES=delays.cases(number),
        DRIVERS=selected.DRIVERS | {FILE: sha256(instrument).hexdigest()},
        projection=projection,
        command=delays.command,
        observations=observations,
        paired=copy,
    )
    return run()


def publish(number):
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("matrix", "folder", "output"):
        cli.add_argument(name, type=Path)
    a = cli.parse_args()
    selected, book, builds = source_inputs(number, a.matrix.resolve(strict=True))
    expected = set(product("B", delays.cases(number), paired.ENGINES, VIEWS))
    rows = attempts([a.folder], expected, SimpleNamespace(observations=observations), book, builds)
    raw = git(ROOT, "show", book["branches"][FE]["commit"] + ":" + blank.PREFIX + FILE)
    source = selected.DRIVERS[FILE]
    report = dict(
        batch=book["batch"],
        source=source,
        tool=digest(Path(__file__)),
        counter=digest(HOOK),
        fixture=sha256(observe(raw, source)).hexdigest(),
        observations=list(rows.values()),
    )
    with a.output.open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)


if __name__ == "__main__":
    require(
        len(sys.argv) > 2 and sys.argv[1] in ("run", "publish") and sys.argv[2] in ("012", "013"),
        "run/publish number",
    )
    fn = launch if sys.argv.pop(1) == "run" else publish
    sys.exit(fn(sys.argv.pop(1)))
