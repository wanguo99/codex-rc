"""Reconcile the archived 019 runs and separate new, private Firefox observations."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from batch import FE, ROOT, git, read_pins, require
from order_023_seen_results import read
from preflight_probe_report import exact
from quota_023_trace import project
import quota_navigation as nav
from receipt_023 import DOC, output
import replay_evidence
import replay_refresh
from scripts.build.common import digest

ARCHIVE = ROOT / "docs/acceptance/019"
HISTORY = {"navigation": "supplement", "nav-profile": "supplement", "nav-retry": "refresh-retry"}
FRESH = ("control", "operations", "targets", "limits")
WIRE = {"document", "sent204", "headers", "prefix", "last"}
PAGE = {
    *FRESH,
    "fetchStart",
    "fetchHeaders",
    "fetchAbort",
    "fetchError",
    "observedLimits",
    "firstRequest",
    "secondRequest",
    "sent",
    "response204",
    "otherDocument",
    "requestfinished",
    "requestfailed",
    "cancelPassed",
    "settled",
    "secondCall",
    "bindingAborted",
    "interrupted",
    "nsAbort",
    "navigationFailed",
    "exception",
    "timeout",
}


def markers(path, allowed):
    require(path.is_file() and not path.is_symlink(), "Missing observer")
    result = []
    for line in path.read_text().splitlines():
        key, stamp = line.split()
        require(key in allowed and stamp.isdigit() and len(stamp) == 13, "Unexpected observer output")
        require(not result or result[-1][1] <= int(stamp), "Clock moved backwards")
        result.append([key, int(stamp)])
    return result


def navigation_receipt(events, report, page, wire):
    """Keep the original verdict. Independently confirm one cancelled document and one real reload."""
    names = [k for k, _ in page]
    timeline = [
        "firstRequest",
        "cancelPassed",
        "response204",
        "requestfailed",
        "settled",
        "secondCall",
        "secondRequest",
    ]
    expected = dict(held=1, delayMs=4000, reloads=2, cancelled=1, entryReads=1)
    return (
        report["timing"] == expected
        and all(type(v) is int for v in report["timing"].values())
        and [k for k, _ in wire] == ["document", "sent204"]
        and [k for k in names if k in timeline] == timeline
        and "requestfinished" not in names
        and names.count("fetchStart") == 3
        and names.count("fetchError") == 1
        and names.count("fetchHeaders") == 2
        and events["installed"] == 2
        and events["freshPendingRequests"] == 1
        and replay_refresh.blank_result("blank-immediate", report, {"F16-011.cancel"})
    )


def received(records, sent):
    """First response per route for requests started after the H096 response. No navigation inference."""
    routes = {}
    seen = {}
    for stamp, device, event, *values in records:
        if stamp <= sent or device != 1:
            continue
        if event == "request" and values[1] in ("H045", "H067", "H086", "H064"):
            routes[values[0]] = values[1]
        elif event == "response" and values[0] in routes and values[1] == 200:
            seen.setdefault(routes[values[0]], [values[0], stamp - sent])
    return seen


def observe(name, page, wire, events, timing):
    seen = [k for k, _ in page]
    stages = [k for k, _ in wire]
    require(seen.count("sent") == 1 and seen.count("fetchStart") >= 1, "Unobserved first request")
    require(seen.index("fetchStart") < seen.index("sent"), "No initial quota read")
    require(stages.count("document") == min(timing["reloads"], 1), "Missing navigation")
    require(stages.count("sent204") == timing["cancelled"], "Unmatched 204")
    require(seen.count("secondCall") == events["reloadStarted"], "Second reload mismatch")
    require(("settled" in seen) == (name == "nav-wait" and "secondCall" in seen), "Wrong navigation gate")
    if "settled" in seen:
        require(
            seen.index("cancelPassed") < seen.index("settled") < seen.index("secondCall")
            and any(k in seen[: seen.index("settled")] for k in ("requestfinished", "requestfailed")),
            "Unsettled navigation",
        )
    if "cancelPassed" in seen:
        ordered = seen[seen.index("firstRequest") : seen.index("cancelPassed")]
        require(all(ordered.count(k) == 1 for k in FRESH), "Missing fresh response")
    require(("headers" in stages) == (name in ("nav-hold", "nav-prefix")), "Wrong hold input")
    require(("prefix" in stages) == (name == "nav-prefix"), "Wrong body input")
    if "prefix" in stages:
        require(stages[:2] == ["headers", "prefix"], "Invalid response order")
    if "last" in stages:
        require(stages[:4] == ["headers", "prefix", "document", "last"], "Premature completion")
    require(("sent204" not in stages) or stages.index("document") < stages.index("sent204"), "Premature 204")
    require(seen.count("firstRequest") == stages.count("document"), "Navigation request mismatch")
    require(seen.count("secondRequest") == max(0, timing["reloads"] - 1), "Second document mismatch")
    require(seen.count("response204") <= stages.count("sent204"), "Unsent 204")
    if "headers" in stages:
        before = seen[: seen.index("sent")]
        require(
            ("observedLimits" in before) == (events.get("limitsHeaders") == 200), "Header timing mismatch"
        )
    start = page[seen.index("sent")][1]
    return dict(page=[[k, t - start] for k, t in page], wire=[[k, t - start] for k, t in wire])


def detail(folder, row, fresh):
    case = row["case"]
    stem = folder / "private" / "-".join(row[k] for k in ("group", "case", "engine", "view"))
    out = stem.with_suffix(".out")
    trace = stem.with_suffix(".trace")
    require(digest(out) == row["raw"] and digest(trace) == row["trace"], "Unbound private raw")
    report, records = read(out), read(trace)
    events, timing = row["refresh"]["events"], row["refresh"]["timing"]
    requests = project(records)
    [sent] = [r for r in requests if r["route"] == "H096"]
    reads = [r for r in requests if r["route"] == "H064"]
    require(
        events["confirmedSend"] == 1
        and {r[1] for r in records} == {1}
        and sent["status"] == 200
        and "failed" not in sent
        and "F16-011.send" in row["checks"]
        and reads
        and reads[0]["start"] < sent["start"],
        "Unconfirmed message or missing quota request",
    )
    profile = {k: row[k] for k in ("group", "case", "view", "state", "raw", "trace", "browser")}
    profile.update(
        line=row.get("line"),
        afterAck200=received(records, sent["headers"]),
        timing=timing,
        requests=[r for r in requests if r["route"] in ("H064", "H096")],
        sockets=[[r[0], r[2], r[3]] for r in records if r[2] in ("socket", "close")],
        checkpoints=[
            k
            for k in row["checks"]
            if k in {"F16-011.send", "F16-011.cancel", "INT-035.pending", "F16-011.read", "W20-057/066"}
        ],
        serviceChecks=len(report["serviceChecks"]),
        counters={
            k: events[k]
            for k in (
                "installed",
                "connections",
                "disconnected",
                "limitsHeaders",
                "limitsInterrupted",
                "quotaInterval",
                "reloadStarted",
                "reloadHistoryReceived",
            )
            if k in events
        },
    )
    if fresh:
        require(nav.check(row, report) == (row["state"] == "passed"), "Additional checks disagree")
        page, wire = [Path(str(trace) + ext) for ext in (".page", ".wire")]
        browser, server = markers(page, PAGE), markers(wire, WIRE)
        require(
            sum(k == "fetchStart" for k, _ in browser) == len(reads)
            and sum(k == "observedLimits" for k, _ in browser) == sum("status" in r for r in reads),
            "H064 observer mismatch",
        )
        profile.update(observe(case, browser, server, events, timing))
        if case == "nav-wait":
            profile["navigationOnly"] = navigation_receipt(events, report, browser, server)
        profile.update(pageDigest=digest(page), wireDigest=digest(wire))
    return profile


def fixtures(commit):
    result = {}
    for ext, expected in nav.history.FIXTURES.items():
        src = git(ROOT, "show", f"{commit}:scripts/frontend_acceptance/fe13_blank_pair.{ext}")
        require(sha256(src).hexdigest() == expected, "Unexpected navigation scripts")
        data = nav.instrument(ext, src.decode())
        result[ext] = dict(original=expected, observed=sha256(data.encode()).hexdigest())
    return result


def gather(root, run):
    matrix = root / "matrix"
    nav.source(matrix)
    pins = read_pins(nav.PINS)
    folders = {k: root / k for k in HISTORY} | {g: run / g for g in nav.JOBS}
    files = replay_evidence.render(pins, matrix, folders.values())
    summary = json.loads(files["runs.json"])
    rows = list(map(json.loads, files["paired.jsonl"].splitlines()))
    original = read(ARCHIVE / "matrix.json")
    require(original["batch"] == summary["batch"] == nav.BATCH, "Unexpected matrix")
    for g in nav.JOBS:
        for k in replay_evidence.PROOF:
            require(summary["groups"][g][k] == original["groups"][g][k], "Different 019 group")
    result = dict(
        batch=nav.BATCH,
        pins=pins,
        groups=summary["groups"],
        fixtures=fixtures(pins[FE]),
        observer=digest(Path(nav.__file__)),
        reader=digest(Path(__file__)),
        runs={},
    )
    for name, folder in folders.items():
        descriptor = summary["attempts"][name]
        attempt = descriptor["attempt"]
        selected = [r for r in rows if r["attempt"] == attempt]
        current = name in nav.JOBS
        if current:
            require(
                descriptor["tools"]["quota_navigation.py"] == digest(Path(nav.__file__)), "Wrong observer"
            )
            require(
                [(r["group"], r["case"], r["engine"], r["view"]) for r in selected]
                == [(name, k, "firefox", "desktop") for k in ("clients", *nav.JOBS[name])],
                "Wrong selection",
            )
        else:
            location = ARCHIVE / HISTORY[name]
            exact(descriptor, read(location / "runs.json")["attempts"][name], "Changed first run")
            evidence = map(json.loads, (location / "paired.jsonl").read_text().splitlines())
            exact(selected, [r for r in evidence if r["attempt"] == attempt], "Changed first report")
        pilot = [r for r in selected if r["case"] == "clients"]
        require(pilot and all(r["state"] == "passed" for r in pilot), "Missing double-device pilot")
        result["runs"][name] = dict(
            **{k: descriptor[k] for k in ("attempt", "journal", "source", "state")},
            passedPilots=len(pilot),
            rows=[detail(folder, r, current) for r in selected if r["case"] != "clients"],
        )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("root", type=Path, help="019 matrix parent with navigation, nav-profile and nav-retry")
    cli.add_argument("output", type=Path, help="Private diagnostic root")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true")
    mode.add_argument(
        "--private", action="store_true", help="Record a distinct reproduction beside the private run"
    )
    args = cli.parse_args()
    data = gather(args.root, args.output)
    target = DOC
    if args.private:
        target = args.output.resolve(strict=True)
        require(
            target.is_relative_to(ROOT / ".local") and not target.stat().st_mode & 0o077, "Need private run"
        )
    output(target / "quota-navigation.json", data, args.export or args.private)
    for name, run in data["runs"].items():
        print(name, run["attempt"], run["state"], len(run["rows"]))
    raise SystemExit(int(any(run["state"] != "finished" for run in data["runs"].values())))
