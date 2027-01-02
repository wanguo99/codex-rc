"""Check the single FE10.7 UI replay independently of the progress ledger."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from matrix import INVENTORY, PROGRESS, require
from pair_evidence import ENGINES

BOUNDARIES = PROGRESS.with_name("frontend-fe10-7-ui.jsonl")
BUILD = TEST = "66593d8e3acd0463ee4c0f00496a9b818af333f2"
PANEL = "frontend/tests/workspace-panel-guards.mjs"
SWIPE = "frontend/tests/swipe-boundaries.mjs"

# The same five launcher states are checked both with and without a new focus owner.
LAUNCHERS = ("available", "disabled", "inert", "hidden", "negative")
PANELS = {
    "W04-006.locked": "101-124",
    "W04-006.revoked": "125-142",
    "W06-006.empty": "145-159",
    "W06-006.nested": "160-179",
    "W06-006.unlocked": "180-184",
    "W24-014.discard": "214-237",
    "W24-014.late": "238-287",
    "W24-015.discard": "214-237",
    "W24-192.disabled-cycle": "247-260",
    "W24-015.late": "238-287",
    **{f"W24-191.{state}": "291-343" for state in LAUNCHERS},
    **{f"W24-192.{state}.moved": "291-343" for state in LAUNCHERS},
}
# The W lists belong to individual paths, not the whole menu or plan suite.
SWIPES = {
    "second-contact": ("241-246", ["W07-039", "W07-092"], ["W07-428"]),
    "cancel": ("241-246", ["W07-040"], ["W07-428"]),
    "preference-round-trip": ("251-271", ["W07-045"], ["W07-045", "W07-428"]),
    "epoch-replaced": ("273-321", ["W07-045", "W07-040"], ["W07-045", "W07-428"]),
    "account-replaced": ("273-321", ["W07-045", "W07-039"], ["W07-045", "W07-428"]),
    "commit-transcript": ("323-375", ["W07-039", "W07-091"], ["W07-428"]),
    "commit-header": ("323-375", ["W07-040", "W07-091"], []),
}
LATE = {"preference-round-trip", "epoch-replaced", "account-replaced"}


def cases():
    for key, lines in PANELS.items():
        mobile = key.startswith("W24-015.") or key == "W24-192.disabled-cycle"
        yield key, [key.split(".")[0]], f"{PANEL}:{lines}", "mobile" if mobile else "desktop"
    for destination in ("menu", "plan"):
        for path, (lines, menu, plan) in SWIPES.items():
            ids = menu if destination == "menu" else plan
            if ids:
                yield f"{destination}.{path}", ids, f"{SWIPE}:{lines}", "swipe"


def boundary_index(records):
    """Validate one snapshot plus the ordered branches and return per-W line references."""
    expected = list(cases())
    require(len(records) == 1 + len(expected), "Wrong UI branch count")
    header = records[0]
    require(
        header.get("record") == "snapshot"
        and header.get("stage") == "FE10.7"
        and header.get("inventoryCommit") == INVENTORY
        and header.get("commit") == BUILD
        and header.get("testCommit") == TEST
        and header.get("scope") == "synthetic-ui"
        and header.get("command") == "npm --prefix frontend run test:workspace-boundaries"
        and set(header.get("input", {})) == {"desktop", "mobile", "swipe"}
        and header.get("boundary")
        and header.get("shared")
        == [
            f"{PANEL}:14-39",
            f"{PANEL}:345-350",
            f"{SWIPE}:89-123",
            f"{SWIPE}:181-210",
            f"{SWIPE}:217-240",
            f"{SWIPE}:372-393",
        ]
        and set(header.get("engines", {})) == set(ENGINES),
        "Wrong UI snapshot",
    )
    for engine in ENGINES:
        run = header["engines"][engine]
        require(
            run.get("touch") == ("cdp" if engine == "chromium" else "dom")
            and run.get("swipeViewport") == [390, 844]
            and all(
                type(run.get(k)) is int and run[k] == v
                for k, v in (
                    ("exit", 0),
                    ("panel", 20),
                    ("menu", 7),
                    ("plan", 6),
                    ("menuDetails", 0),
                    ("planDetails", 1),
                    ("swipeNonAuthWrites", 0),
                )
            ),
            f"Wrong input or outcome for {engine}",
        )
    refs = defaultdict(list)
    for n, (key, ids, test, mode) in enumerate(expected, 2):
        row = records[n - 1]
        observed = row.get("passed", {})
        require(
            row.get("record") == ("panel" if key in PANELS else "swipe")
            and row.get("id") == key
            and row.get("ids") == ids
            and row.get("test") == test
            and row.get("input") == mode
            and isinstance(row.get("result"), str)
            and row["result"].strip()
            and set(observed) == set(ENGINES)
            and all(x is True for x in observed.values()),
            f"Wrong or incomplete UI branch {key}",
        )
        if key == "W24-191.negative":
            before = row.get("before", {})
            require(
                set(before) == set(ENGINES) and all(v is False for v in before.values()),
                "Missing negative-tabindex regression",
            )
        else:
            require("before" not in row, f"Unexpected comparison for {key}")
        path = key.split(".", 1)[1]
        if path in LATE:
            ends = row.get("browserEnd", {})
            require(
                row.get("forcedEnd") is True
                and set(ends) == set(ENGINES)
                and all(ends[e] is (e == "chromium" and path != "account-replaced") for e in ENGINES),
                f"Wrong stale release for {key}",
            )
        else:
            require("browserEnd" not in row and "forcedEnd" not in row, f"Unexpected stale release for {key}")
        for wid in ids:
            refs[wid].append(f"{BOUNDARIES.name}:{n}")
    return dict(refs)


def read_logs(directory, engine):
    """Read only the two boundary scripts' output, ignoring npm's banner."""
    task = "test:workspace-boundaries"
    status = (directory / f"ui-{engine}.done").read_text().splitlines()
    require([line for line in status if line.startswith(task + " ")] == [task + " 0"], f"Failed {engine} run")
    log = (directory / f"ui-{engine}-{task}.log").read_text()
    items = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    require(
        len(items) == len(PANELS) + 2 and all(row.get("engine") == engine for row in items),
        f"Missing {engine} reports",
    )
    *panels, menu, plan = items
    require(
        menu["destination"] == "menu"
        and plan["destination"] == "plan"
        and menu["touch"] == plan["touch"]
        and menu["viewport"] == plan["viewport"]
        and all(type(x["details"]) is int for x in (menu, plan))
        and all(type(x["nonAuthWrites"]) is int and x["nonAuthWrites"] == 0 for x in (menu, plan)),
        f"Wrong {engine} swipe reports",
    )
    run = dict(
        exit=0,
        touch=menu["touch"],
        swipeViewport=[menu["viewport"]["width"], menu["viewport"]["height"]],
        panel=len(panels),
        menu=len(menu["cases"]),
        plan=len(plan["cases"]),
        menuDetails=menu["details"],
        planDetails=plan["details"],
        swipeNonAuthWrites=0,
    )
    branches = [(p["id"], [p["id"].split(".")[0]], None) for p in panels]
    for report in (menu, plan):
        for case in report["cases"]:
            branches.append((report["destination"] + "." + case["path"], case["ids"], case.get("browserEnd")))
    return run, branches


def verify_failure(directory, engine):
    """The old run stopped at the no-owner negative case, before any moved variants."""
    text = (directory / f"{engine}.log").read_text()
    prefix = list(PANELS)[: list(PANELS).index("W24-191.negative")]
    require(
        [json.loads(line) for line in text.splitlines() if line.startswith("{")]
        == [{"engine": engine, "id": key} for key in prefix]
        and "AssertionError [ERR_ASSERTION]: negative" in text
        and "workspace-panel-guards.mjs:337:" in text
        and "actual: [ true, true, 1, true ]" in text
        and "expected: [ true, true, 0, false ]" in text,
        f"Wrong pre-fix focus result for {engine}",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs", type=Path, help="Directory with the original UI logs and exit codes")
    parser.add_argument("--red", type=Path, help="Optional directory with the three pre-fix focus logs")
    args = parser.parse_args()
    records = [json.loads(line) for line in BOUNDARIES.read_text().splitlines()]
    index = boundary_index(records)
    if args.red:
        for engine in ENGINES:
            verify_failure(args.red, engine)
    if args.logs:
        for engine in ENGINES:
            run, branches = read_logs(args.logs, engine)
            require(run == records[0]["engines"][engine], f"Wrong {engine} summary")
            for row, (key, ids, end) in zip(records[1:], branches, strict=True):
                require(
                    row["id"] == key and row["ids"] == ids and row.get("browserEnd", {}).get(engine) is end,
                    f"Wrong {engine} log entry {key}",
                )
    print(f"FE10.7 UI: {len(index)} W, {len(records) - 1} branches per engine, {len(ENGINES)} engines")


if __name__ == "__main__":
    main()
