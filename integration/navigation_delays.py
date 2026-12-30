"""Exercise the exact 4,000 ms and 950 ms inputs listed in the fixed FE13 lab self-test."""

import argparse
from itertools import product
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from batch import FE, ROOT, git, require
import blank_012 as blank
from candidate_controls import bound
import explain
from frontend_increment import reviewed
import navigation_013 as newer
import navigation_recovery as recovery
from navigation_review import VIEWS, attempts, read_report, source_inputs
import paired
from scripts.build.common import digest

DELAYS = {"cancel": 4000, "body-cancel": 950}


def command(group, case, view):
    require(group == "B" and case in DELAYS, "Python gate only")
    cmd = newer.command(group, case, view)
    i = cmd.index("--reload-ms") + 1
    cmd[i] = str(DELAYS[case])
    return cmd


def observations(raw, code, group, case, engine, view, count):
    require(group == "B" and case in DELAYS, "Unknown case")
    data = read_report(raw)
    events = data.get("events", {})
    timing = data.get("timing", {})
    require(
        all(
            k in blank.NAMES or blank.ERROR.fullmatch(k) or (case == "body-cancel" and k in newer.BODY)
            for k in events
        )
        and set(timing) <= {"delayMs", "reloads", "held", "cancelled"}
        and all(type(n) is int and n >= 0 for n in [*events.values(), *timing.values()])
        and (not timing or timing["delayMs"] == DELAYS[case]),
        "Unknown timing or counters",
    )
    check = bound(explain.blank_result, BLANK_PAGE=explain.BLANK_PAGE | {"F16-011.cancel"})
    result = bound(paired.summarize, blank_result=check)(
        data, code, engine, group, "blank-immediate", count, view
    )
    if result["passed"]:
        require(
            timing == dict(delayMs=DELAYS[case], reloads=2, held=1, cancelled=1)
            and blank.NAMES <= events.keys()
            and events["confirmedSend"] == events["reloadStarted"] == events["reloadHistoryReceived"] == 1
            and events["reloadHistoryRequests"] >= 1,
            "Incomplete counters",
        )
        if case == "body-cancel":
            require(
                events.get("limitsHeaders") == 200
                and events.get("limitsInterrupted") == 1
                and not events.get("limitsFinished"),
                "Missing body interruption",
            )
    return dict(**result, timing=timing, events=events)


def cases(number):
    pins, _ = reviewed(number)
    require(number in ("012", "013"), "Unknown FE build")
    source = git(ROOT, "show", pins[FE] + ":" + blank.PREFIX + "test_fe13_lab.py").decode()
    jobs = ("cancel",) if number == "012" else tuple(DELAYS)
    for job in jobs:
        flag = "--hold-limits" if job == "cancel" else "--hold-limits-body"
        require(
            source.count(f'"--cancel-reload", "{flag}", "--reload-ms", "{DELAYS[job]}"') == 1,
            "Changed FE input",
        )
    return jobs


def launch(n):
    proven = blank if n == "012" else newer
    projection = recovery.projection if n == "012" else bound(recovery.projection, reviewed=newer.inputs)
    return bound(
        blank.main,
        CASES=cases(n),
        DRIVERS=proven.DRIVERS,
        projection=projection,
        command=command,
        observations=observations,
    )()


def publish(n):
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("matrix", "folder", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--repeat", type=Path, nargs="+", default=[])
    a = p.parse_args()
    _, book, builds = source_inputs(n, a.matrix.resolve(strict=True))
    active = set(product("B", cases(n), paired.ENGINES, VIEWS))
    rules = SimpleNamespace(observations=observations)
    first = attempts([a.folder], active, rules, book, builds)
    bad = {key for key, row in first.items() if not row["passed"]}
    replay = attempts(a.repeat, bad, rules, book, builds) if bad or a.repeat else {}
    data = dict(
        batch=book["batch"],
        tool=digest(Path(__file__)),
        first=list(first.values()),
        retest=list(replay.values()),
    )
    with a.output.open("x") as f:
        print(json.dumps(data, indent=2, sort_keys=True), file=f)
    print(len(first), len(bad), len(replay), sum(not x["passed"] for x in replay.values()))


if __name__ == "__main__":
    require(len(sys.argv) > 2 and sys.argv[1] in ("run", "publish"), "run/publish number")
    handler = launch if sys.argv.pop(1) == "run" else publish
    sys.exit(handler(sys.argv.pop(1)))
