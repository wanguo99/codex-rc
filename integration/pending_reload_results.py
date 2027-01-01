"""Validate WebKit request identities, the archived baseline and separate old-document probes."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from batch import FE, ROOT, git, read_pins, require
from order_023_seen_results import read
import pending_reload as driver
from preflight_probe_report import exact
from receipt_023 import DOC, output
import replay_evidence as reader
import replay_trace
from scripts.build.common import digest

LABELS = {
    "ack",
    "revision",
    "held",
    "pending",
    "synchronous",
    "beforeHide",
    "hidden",
    "hide",
    "resolved",
    "rejected",
    "otherFrame",
    "controlFailed",
    "operationsFailed",
    "targetsFailed",
    "pendingAccess",
    "otherError",
    "navigated",
    "networkPending",
    "reload",
}
COUNTS = {
    "priorPendingRequests",
    "freshPendingRequests",
    "reloadHistoryReceived",
    "reload_pending_errors",
    "pagePendingAccess",
    "duringReloadPendingAccess",
    "requestCancelled",
    "unhandledRejection",
    "pagehide",
    "installed",
    "confirmedSend",
}


def partition(records):
    """Use the observed document bootstrap as a divider only, never to assign unobserved writes."""
    trace = replay_trace.check(records)
    require({r[1] for r in trace} == {1}, "Expected one WebKit page")
    requests = {r[3]: r[4] for r in trace if r[2] == "request"}
    [sent] = [n for n, name in requests.items() if name == "H096"]
    [i] = [i for i, r in enumerate(trace) if r[2:] == ["response", sent, 200]]
    require(not any(r[2:] == ["failed", sent] for r in trace), "Failed H096")
    starts = [j for j, r in enumerate(trace) if j > i and r[2] == "request" and r[4] in ("H027", "H028")]
    require(starts, "No new document bootstrap")
    j = starts[0]
    origin = trace[i][0]
    prior = [r[3] for r in trace[:j] if r[2] == "request" and r[4] == "H070"]
    after = [r[3] for r in trace[j:] if r[2] == "request" and r[4] in ("H070", "H108")]
    ok = {r[3] for r in trace if r[2] == "response" and r[4] == 200}
    failed = {r[3] for r in trace if r[2] == "failed"}
    require(
        prior and {requests[n] for n in after if n in ok - failed} == {"H070", "H108"},
        "Missing fresh response",
    )
    during = []
    for stamp, _, event, *values in trace[i + 1 : j]:
        if event == "request":
            during.append([stamp - origin, values[1], values[0]])
        elif event in ("response", "failed", "pageerror", "framereceived", "close"):
            during.append([stamp - origin, event, *values])
    return dict(
        message=sent,
        untilBootstrap=during,
        firstBootstrap=[trace[j][0] - origin, *trace[j][3:]],
        priorH070=len(prior),
        afterBootstrap=[[requests[n], n, n in ok - failed] for n in after],
    )


def steps(records, case, errors):
    names = [k for k, t in records]
    require(all(k in LABELS and type(t) is int for k, t in records), "Unsafe page labels")
    require([t for _, t in records] == sorted(t for _, t in records), "Observer clock reversed")
    # The History API can emit more framenavigated events after the one document replacement.
    require(
        [k for k in names if k in ("ack", "reload", "hide")] == ["ack", "reload", "hide"]
        and "navigated" in names
        and names.index("navigated") > names.index("hide"),
        "Unexpected document order",
    )
    require(names.count("pendingAccess") == errors, "Mismatch with page error handler")
    require(
        names.count("held") == (names.count("revision") if case == driver.CONTROL else 0),
        "Unexpected interception",
    )
    require("networkPending" in names[names.index("navigated") :], "No fresh request")
    if "synchronous" in names:
        i = names.index("synchronous")
        require(
            "revision" in names[:i] and names[i - 1] == "pending" and "held" not in names, "No live callback"
        )
    zero = records[names.index("ack")][1]
    return [[k, t - zero] for k, t in records]


def effect(data):
    """Distinguish a diagnostic that took effect from a passing base page on which no event arrived."""
    names = [k for k, _ in data["steps"]]
    window = data["untilBootstrap"]
    cancelled = {r[2] for r in window if r[1] == "failed"}
    routes = {r[1] for r in window if r[1] in {"H067", "H045", "H086"} and r[2] in cancelled}
    if (
        routes != {"H067", "H045", "H086"}
        or any(r[1] == "H070" for r in window)
        or not any(r[1] == "framereceived" for r in window)
        or data["counts"]["requestCancelled"] < 3
        or names.count("revision") != 1
        or not names.index("reload") < names.index("revision") < names.index("hide")
    ):
        return "not-demonstrated"
    if any(
        k not in names or names.index(k) > names.index("revision")
        for k in ("operationsFailed", "targetsFailed", "controlFailed")
    ):
        return "not-demonstrated"
    if data["case"] == driver.CONTROL:
        valid = (
            names.count("held") == 1
            and names.index("revision") < names.index("held") < names.index("hide")
            and "pending" not in names
            and data["state"] == "passed"
            and data["serviceChecks"] == 4
        )
        return "held-no-old-fetch" if valid else "not-demonstrated"
    signature = ["revision", "pending", "synchronous", "beforeHide", "pendingAccess", "rejected", "hide"]
    if (
        [k for k in names if k in signature] == signature
        and data["failedAt"] == "FE3.account.scope"
        and data["state"] == "failed"
        and data["counts"].get("reload_pending_errors") == 1
        and sum(r[1] == "pageerror" for r in window) == 1
    ):
        return "synchronous-old-fetch"
    if "pending" not in names and data["state"] == "passed" and data["serviceChecks"] == 4:
        return "delivered-no-old-fetch"
    return "not-demonstrated"


def detail(folder, row, fresh):
    stem = folder / "private" / "-".join(row[k] for k in ("group", "case", "engine", "view"))
    raw, trace = stem.with_suffix(".out"), stem.with_suffix(".trace")
    require(digest(raw) == row["raw"] and digest(trace) == row["trace"], "Changed observations")
    report = read(raw)
    counts = {k: v for k, v in report["events"].items() if k in COUNTS}
    checks = row["checks"]
    require(
        all(type(v) is int and v >= 0 for v in counts.values())
        and counts["confirmedSend"] == counts["reloadHistoryReceived"] == counts["pagehide"] == 1
        and counts["installed"] == 2
        and counts["freshPendingRequests"] >= 1
        and all(checks.count(k) == 1 for k in ("INT-035.pending", "F16-011.send", "F16-011.read"))
        and counts["pagePendingAccess"] == row["errors"].get("pageerror", 0),
        "Incomplete pending, history or page error checks",
    )
    data = {k: row[k] for k in ("group", "case", "view", "browser", "state", "raw", "trace")}
    data.update(
        counts=counts,
        serviceChecks=len(report["serviceChecks"]),
        checks=len(checks),
        failedAt=row.get("failure"),
        **partition(read(trace)),
    )
    if fresh:
        require(driver.assess(row, report) == (row["state"] == "passed"), "Wrong attached verdict")
        path = Path(str(trace) + ".steps")
        require(path.is_file() and not path.is_symlink(), "Missing observer")
        records = [(key, int(ts)) for key, ts in (s.split() for s in path.read_text().splitlines())]
        data.update(steps=steps(records, row["case"], counts["pagePendingAccess"]), stepsDigest=digest(path))
        data["observed"] = effect(data)
    return data


def gather(root, run, label):
    matrix = root / "matrix"
    actual, pinfile = driver.source(matrix)
    require(actual == label, "Wrong fixed source")
    pins = read_pins(pinfile)
    scripts = driver.navigation_019.FIXTURES
    for ext, sha in scripts.items():
        src = git(ROOT, "show", f"{pins[FE]}:scripts/frontend_acceptance/fe13_blank_pair.{ext}")
        require(sha256(src).hexdigest() == sha, "Changed FE fixture")
    observed = sha256(
        driver.instrument(
            git(ROOT, "show", f"{pins[FE]}:scripts/frontend_acceptance/fe13_blank_pair.mjs").decode()
        ).encode()
    ).hexdigest()
    old = "blank-webkit"
    folders = {old: root / old} | {g: run / label / g for g in driver.TASKS[label]}
    files = reader.render(pins, matrix, folders.values())
    summary = json.loads(files["runs.json"])
    rows = list(map(json.loads, files["paired.jsonl"].splitlines()))
    archive = ROOT / "docs/acceptance" / label
    published = read(archive / "matrix.json")
    require(published["batch"] == summary["batch"] == driver.LOCKS[label][0], "Different batch")
    for group, proof in summary["groups"].items():
        require(all(proof[k] == published["groups"][group][k] for k in reader.PROOF), "Different group")
    runs = {}
    for name, folder in folders.items():
        descriptor = summary["attempts"][name]
        select = [r for r in rows if r["attempt"] == descriptor["attempt"]]
        if name == old:
            location = archive / "additional"
            exact(descriptor, read(location / "runs.json")["attempts"][old], "Changed old run")
            detailed = map(json.loads, (location / "paired.jsonl").read_text().splitlines())
            exact(
                select, [r for r in detailed if r["attempt"] == descriptor["attempt"]], "Changed old verdict"
            )
        else:
            require(
                descriptor["tools"]["pending_reload.py"] == digest(Path(driver.__file__)), "Unverified driver"
            )
            require(
                [(r["group"], r["case"], r["engine"], r["view"]) for r in select]
                == [(name, c, "webkit", "desktop") for c in ("clients", *driver.TASKS[label][name])],
                "Unverified observer selection",
            )
        pilots = [r for r in select if r["case"] == "clients"]
        require(pilots and all(r["state"] == "passed" for r in pilots), "No validated pilot")
        runs[name] = dict(
            **{k: descriptor[k] for k in ("attempt", "source", "journal", "state")},
            passedPilots=len(pilots),
            rows=[detail(folder, r, name != old) for r in select if r["case"] != "clients"],
        )
    return dict(
        batch=summary["batch"], groups=summary["groups"], pins=pins, observedFixture=observed, runs=runs
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("root18", type=Path)
    cli.add_argument("root19", type=Path)
    cli.add_argument("run", type=Path)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--export", action="store_true")
    group.add_argument("--private", action="store_true")
    args = cli.parse_args()
    record = dict(
        observer=driver.SHA,
        driver=digest(Path(driver.__file__)),
        reader=digest(Path(__file__)),
        fixtures=driver.navigation_019.FIXTURES,
        batches={
            label: gather(root, args.run, label)
            for label, root in [("018", args.root18), ("019", args.root19)]
        },
    )
    target = DOC
    if args.private:
        target = args.run.resolve(strict=True)
        require(
            target.is_relative_to(ROOT / ".local") and not target.stat().st_mode & 0o077,
            "Private output required",
        )
    output(target / "pending-reload.json", record, args.export or args.private)
    states = []
    for label, batch in record["batches"].items():
        for name, run in batch["runs"].items():
            print(label, name, run["attempt"], run["state"])
            states.append(run["state"])
            if any(r.get("observed") == "not-demonstrated" for r in run["rows"]):
                states.append("incomplete")
    raise SystemExit(int(any(state != "finished" for state in states)))
