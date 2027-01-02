"""Re-read INT-073 private outputs. Match report bytes, but keep induced failures separate."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from batch import ROOT, require, FE
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
import restart_018
from rollup import tls_files
from scripts.build.common import digest
import ssh_touch_review as driver

PRIOR = ROOT / "docs/acceptance/018/restart-ssh.jsonl"
JOURNAL = "adc9f91959083b12a32075047497301216fe623cd8dbf821aa97bfc30928623a"
FLIGHTS = {"manage1": 1, "forms2": 0, "forms3": 0}
# Hash only the structured report line (including its original newline), never raw browser text.
REPORTS = {
    1: "14e8fa16079b4ef2e1476fc3b5cfafbea7c2a6244977f919aeebd07c14f61419",
    0: "2418f7e37f48b04d39cc2fcb5e973018f14369d1b037f323c8996dca808202b0",
}


MISSING = "a26810e568cdafb0a29b9481879ca5343f350317e21041e002ec7fc26cf3ffd4"


def signature(folder, code, proof, assets, missing=False):
    label = folder / "-".join(driver.KEY)
    out, err = label.with_suffix(".out"), label.with_suffix(".err")
    state, details = restart_018.collect(code, out, err, proof, assets, driver.KEY)
    lines = out.read_bytes().splitlines(keepends=True)
    (report,) = [line for line in lines if line.startswith(b'{"engine":')]
    require(
        sha256(report).hexdigest() == (MISSING if missing else REPORTS[code]) and details["assets"],
        "Different browser report",
    )
    data = json.loads(report, object_pairs_hook=unique)
    for i, check in enumerate(data["checks"]):
        touch = i >= 11
        require(
            check["input"] == ("touch" if touch else "mouse")
            and check["viewport"] == (dict(width=390, height=844) if touch else dict(width=1360, height=840)),
            "Wrong viewport",
        )
    require(
        [item["id"] for item in data["checks"][13:15]] == ["W06-103", "W06-044"]
        and data["checks"][14]["check"].endswith("ssh_forms_pair.mjs:130"),
        "Online checks incomplete",
    )
    require(
        state == ("failed" if code else "passed")
        and details["native"] == ({} if code else dict(verified=1, targets=3)),
        "Unexpected native postconditions",
    )
    return (
        data,
        dict(state=state, **details),
        [json.loads(line[6:], object_pairs_hook=unique) for line in lines if line.startswith(b"CLOSE ")],
    )


def historical(pins, group, original, proof, assets):
    require(digest(PRIOR) == JOURNAL, "Historical inputs changed")
    result = {}
    for raw in PRIOR.read_bytes().splitlines():
        flight = json.loads(raw, object_pairs_hook=unique)
        name = flight["flight"]
        if name not in FLIGHTS:
            continue
        require(
            name not in result
            and flight["batch"] == driver.asset_origin.BATCH
            and flight["groups"]["B"] == group
            and flight["pins"] == pins,
            "Wrong historical group",
        )
        code = FLIGHTS[name]
        observations = [
            row
            for row in flight["observations"]
            if (row["group"], row["case"], row["engine"], row["view"]) == driver.KEY
        ]
        (row,) = observations
        require(
            row["exit"] == code
            and row["attempt"] == flight["attempt"]
            and ("observeForms" in flight) == (name == "forms3"),
            "Changed historical flight",
        )
        if original is not None:
            _, details, markers = signature(original / name, code, proof, assets)
            require(not markers, "Old report has new trace")
            exact(
                row,
                dict(
                    group="B",
                    case="forms",
                    engine="chromium",
                    view="both",
                    attempt=flight["attempt"],
                    phase="browser",
                    **details,
                ),
                "Changed first or retest",
            )
        result[name] = dict(
            attempt=row["attempt"],
            output=row["output"],
            errors=row["errors"],
            report=REPORTS[code] if original is not None else None,
            exit=code,
            completed=len(row["checks"]),
        )
    require(list(result) == list(FLIGHTS), "Missing first or retest")
    return result


def trace(row, mode):
    require(mode in driver.CASES and row["mode"] == mode, "Control switched")
    missing = mode == "missing"
    normal = mode == "observe"
    steps = {"observe": "done", "missing": "activate", "swallow": "detach"}
    keys = {"mode", "calls", "before", "after", "actions", "step", "begin", "end", "until"}
    timing = ["begin", "end", "until"]
    if not missing:
        keys.add("activated")
        timing.insert(1, "activated")
    require(row.keys() == keys and row["step"] == steps[mode], "Wrong trace or step")
    times = [row[k] for k in timing]
    require(
        all(type(t) is int and 0 <= t <= 120000 for t in times) and times == sorted(times), "Invalid time"
    )
    wait = row["end"] - row.get("activated", row["begin"])
    require(normal or wait >= 9900, "Unexpected short timeout")
    expected = dict(
        role=1,
        matched=int(not missing),
        real=1,
        present=1,
        disabled=False,
        inert=False,
        inside=True,
        hit=True,
    )
    exact(row["before"], expected, "Review initial button state")
    if normal:
        expected.update(role=0, matched=0, real=0, present=0, inside=False, hit=False)
    exact(row["after"], expected, "Unexpected final button state")
    exact(
        row["actions"],
        dict(pointer=int(not missing), clicked=int(not missing), blocked=int(mode == "swallow")),
        "Different event",
    )
    calls = row["calls"]
    sent = 0
    require(0 < len(calls) < 128, "Unexpected request count")
    for call in calls:
        tag = call["tag"]
        require(
            tag in ("connect", "status", "credentials", "targets")
            and call.keys() == {"tag", "sent", "received", "status"}
            and type(call["sent"]) is int
            and type(call["received"]) is int
            and sent <= call["sent"] <= call["received"] <= row["until"]
            and type(call["status"]) is int
            and call["status"] == (202 if tag == "connect" else 200),
            "Unexpected or incomplete request",
        )
        sent = call["sent"]
    connections = [item for item in calls if item["tag"] == "connect"]
    require(len(connections) == 1, "Wrong connect count")
    connect = connections[0]
    require(
        {"credentials", "status"} <= {item["tag"] for item in calls if item["received"] <= connect["sent"]}
        and any(
            item["tag"] == "targets"
            and connect["received"] <= item["sent"] <= item["received"] <= row["begin"]
            for item in calls
        ),
        "Missing open or refreshed target list",
    )
    return row


def review(matrix, folder, original):
    pins, groups = driver.asset_origin.sources(matrix)
    target, proof = groups["B"]
    group = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}
    assets = tls_files(target / "frontend/dist")
    history = historical(pins, group, original, proof, assets)
    state = read(folder / "state.json")
    require(
        re.fullmatch("[a-f0-9]{32}", state["attempt"])
        and state["attempt"] not in {r["attempt"] for r in history.values()},
        "Attempt reused",
    )
    detail = subprocess.check_output(
        ["git", "show", pins[FE] + ":scripts/frontend_acceptance/ssh_detail.mjs"], cwd=ROOT
    )
    require(sha256(detail).hexdigest() == driver.FIXTURE["ssh_detail.mjs"], "Changed original helper")
    probe = Path(restart_018.__file__).with_name("restart_018_probe.py")
    expected = dict(
        attempt=state["attempt"],
        pins=pins,
        batch=driver.asset_origin.BATCH,
        tools=driver.tools(),
        fixtures=driver.FIXTURE,
        group=group,
        setup=digest(folder / "prepare.log"),
        probe=sha256(driver.PROLOGUE.encode() + probe.read_bytes()).hexdigest(),
        cases={},
    )
    observations = {}
    reports = {}
    for mode in driver.CASES:
        missing = mode == "missing"
        code = int(mode != "observe")
        reports[mode], summary, markers = signature(folder / mode, code, proof, assets, missing)
        require(len(markers) == 1, "Missing or repeated observation")
        expected["cases"][mode] = dict(
            state="failed" if code else "finished",
            exit=code,
            stdout=summary.pop("output"),
            stderr=summary.pop("errors"),
            detail=sha256(driver.modified(detail.decode(), mode).encode()).hexdigest(),
        )
        observations[mode] = dict(
            report=MISSING if missing else REPORTS[code], summary=summary, trace=trace(markers[0], mode)
        )
    exact(state, expected, "Changed candidate, tool or private output")
    first, second = reports["missing"], reports["swallow"]
    require(
        (first["line"], second["line"]) == (73, 137)
        and first.keys() == second.keys()
        and [k for k in first if first[k] != second[k]] == ["line"],
        "Different reports beyond caller line",
    )
    return dict(
        issue="INT-073",
        journal=JOURNAL,
        history=history,
        privateHistoryChecked=original is not None,
        diagnostic=expected,
        observations=observations,
        assessor=digest(Path(__file__)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("matrix", "folder", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = review(args.matrix.resolve(strict=True), args.folder, args.original)
    if args.check:
        exact(read(args.output), result, "Changed review")
    else:
        with args.output.open("x") as stream:
            print(json.dumps(result, indent=2, sort_keys=True), file=stream)
    print(
        "INT-073",
        [
            (name, item["summary"]["exit"], item["trace"]["step"])
            for name, item in result["observations"].items()
        ],
    )
