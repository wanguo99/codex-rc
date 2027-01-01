"""Check historical first attempts separately from later synthetic navigation failures."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from batch import FE, INT, ROOT, git, read_pins, require
from message_states import unique
from preflight_probe_report import exact
from replay import diagnostics
from replay_trace import check
from scripts.build.common import digest
import waits_022
import waits_022_results as old
import waits_023_results as new


PUBLIC = ROOT / "docs/acceptance"
ARCHIVES = {
    "018/paired": "00b3da5655f0e1fb60f5d6ada74c643c853f99ca9e2ffae1c3c46162fc01e415",
    "022/paired": "ff15d549e1ec14130cd2fad8bd9881846c26d0db1d2d4862b11009c592de6df0",
    "022/waits": "ee2643f43c9d2350eef0f65312c7eacee29eb171bf3968ff5a680d0b90925707",
    "023/waits": "84b66a05aed0f48890f3105d20dd769e0bac0a75f86c1e5fc5874172c221d701",
}
FIRST = {"B": "web-ab", "D": "web-d"}
CASES = {"C": "selection", "B": "selection", "D": "clients"}
DESKTOP = (
    "W08-131.desktop W08-130.dual W08-131.dual FE3.account.scope W08-130.reloaded FE3.account.scope".split()
)


def source(archive):
    public = PUBLIC / archive
    runs, paired = ((public / key).read_bytes() for key in ("runs.json", "paired.jsonl"))
    require(sha256(runs + paired).hexdigest() == ARCHIVES[archive], "Review changed archive")
    data = json.loads(runs, object_pairs_hook=unique)
    number = archive[:3]
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    require(data["pins"] == pins, "Different candidate")
    if number in ("018", "022"):
        script = git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/fe11_selection_pair.mjs")
        require(
            sha256(script).hexdigest() == waits_022.SOURCES["fe11_selection_pair"][1],
            "Different initial wait",
        )
    for tool in ("replay.py", "replay_trace.mjs"):
        expected = sha256(git(ROOT, "show", pins[INT] + ":integration/" + tool)).hexdigest()
        require(all(run["tools"][tool] == expected for run in data["attempts"].values()), "Changed observer")
    return data["attempts"], [json.loads(line, object_pairs_hook=unique) for line in paired.splitlines()]


def transport(events):
    """Group only same-page, same-serial responses. Absence at trace end is not a failure."""
    totals = Counter()
    requests = {}
    for time, page, kind, *fields in check(events):
        totals[kind] += 1
        if kind == "request":
            serial, api = fields
            requests[page, serial] = [api, serial, time]
        if kind in ("response", "failed"):
            requests[page, fields[0]].append([time, fields[1] if kind == "response" else "failed"])
    return dict(totals=totals, http=list(requests.values()))


def initial(group, events):
    detail = transport(events)
    http = detail["http"]
    require(all(row[1] == 1 for row in events), "Unexpected second device")
    if group == "C":
        exact(
            detail["totals"],
            dict(request=36, response=33, socket=1, framesent=2, framereceived=3),
            "Different browser boundary",
        )
        require(
            all(len(r) == 4 and r[3][1] == 200 for r in http[:33])
            and http[33:] == [["H080", 35, 1822], ["H073", 36, 1825], ["H080", 37, 1825]]
            and [r[0] for r in http if r[1] in (4, 5, 10, 24, 27, 29)]
            == "H020 H027 H045 H108 H102 H074".split(),
            "Wrong login, opening, read marker or tail",
        )
    elif group == "D":
        exact(detail["totals"], dict(request=4, response=2, failed=2, console=7), "Expected startup failures")
        exact(
            http,
            [
                ["H027", 1, 915, [939, "failed"]],
                ["H028", 2, 916, [939, "failed"]],
                ["H027", 3, 1443, [1596, 200]],
                ["H028", 4, 1444, [1554, 200]],
            ],
            "Expected two failed starts and separate retries",
        )
    else:
        require(group == "B" and not events, "Expected empty navigation trace")
    # This exact trace is already stripped to timestamps, page, kind, serial and API/status codes.
    return events


def read_attempt(archive, folder, group, inputs):
    runs, rows = inputs
    name = folder.name
    run = runs[name]
    require(
        run["source"] == digest(folder / "run.json") and run["journal"] == digest(folder / "attempts.jsonl"),
        "Wrong attempt or journal",
    )
    key = (group, CASES[group], "chromium", "desktop" if group == "C" else "touch")
    [row] = [
        r
        for r in rows
        if r["attempt"] == run["attempt"] and tuple(r[k] for k in ("group", "case", "engine", "view")) == key
    ]
    stem = folder / "private" / "-".join(key)
    err = stem.with_suffix(".err").read_bytes()
    raw = stem.with_suffix(".out").read_bytes()
    trace = stem.with_suffix(".trace").read_bytes()
    require(
        sha256(trace).hexdigest() == row["trace"]
        and sha256(raw).hexdigest() == row["raw"]
        and err.startswith(b"RC_NODE ")
        and err.count(b"RC_NODE ") == 1,
        "Changed private evidence",
    )
    exact(
        diagnostics(err),
        {k: row[k] for k in ("nodeExit", "nodeOutput", "clues", "wrapperClues")},
        "Different Node or wrapper evidence",
    )
    events = check(json.loads(trace), successful=row["state"] == "passed")
    require(len(events) == row["events"] and bool(raw) == row["nodeOutput"], "Incomplete observation")
    info = {k: row[k] for k in ("attempt", "state", "events", "trace", "nodeExit", "nodeOutput", "clues")}
    if archive == "018/paired":
        if name == "first-CD":
            require(
                row["state"] == "no-report"
                and row["clues"] == ["closed", "uncaught"]
                and row["exit"] == row["nodeExit"] == 1
                and not raw
                and not row["checks"],
                "Wrong 018 failure",
            )
        else:
            require(row["state"] == "passed" and row["checks"] == DESKTOP, "Missing 018 assertions")
    elif archive == "023/waits":
        new.verdict(name, row)
    else:
        old.verdict(name, row)
    if row["state"] == "passed":
        body = json.loads(raw, object_pairs_hook=unique)
        require(
            row["nodeExit"] == row["exit"] == 0
            and not row["clues"]
            and [item["id"] for item in body["checks"]] == row["checks"]
            and (group == "C" or row["checks"] == new.CHECKS[key[1]]),
            "Wrong passing checks",
        )
        login = new.login_events(events)
        first = next(e for e in events if e[1] == 2)
        require(first[2] == "request", "First device-two event changed")
        info.update(
            checks=len(row["checks"]),
            secondStartMs=first[0],
            loginResponses=[e[3] for e in login if e[2] == "response"],
        )
    elif archive.endswith("/paired"):
        require(name in {"first-CD", *FIRST.values()} and not raw, "Mixed retry or diagnosis")
        info["records"] = initial(group, events)
    else:
        require(not events, "Navigation control sent traffic")
        if row["nodeOutput"]:
            body = json.loads(raw, object_pairs_hook=unique)
            require(
                body["kind"] == "exception"
                and body["failed"] == "start"
                and body["line"] == row["line"]
                and body["checks"] == [],
                "Missing first error",
            )
            info["line"] = row["line"]
    return info


def collect(rc18, rc22, waits23):
    sources = {k: source(k) for k in ARCHIVES}

    def one(archive, folder, group):
        return read_attempt(archive, folder, group, sources[archive])

    return {
        "INT-068": {
            key: one("018/paired", rc18 / key, "C")
            for key in ("first-CD", "retry-selection", "retry-selection-end")
        },
        **{
            issue: {
                "first": one("022/paired", rc22 / FIRST[group], group),
                "serial": one("022/paired", rc22 / "serial-bd", group),
                "waits022": {mode: one("022/waits", rc22 / mode, group) for mode in old.CONTROL},
                "waits023": {
                    mode: one("023/waits", waits23 / group / f"{group}-{mode}", group) for mode in old.CONTROL
                },
            }
            for issue, group in (("INT-092", "B"), ("INT-093", "D"))
        },
    }


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for label in ("rc18", "rc22", "waits23", "output"):
        cli.add_argument(label, type=Path)
    args = cli.parse_args()
    report = collect(args.rc18, args.rc22, args.waits23)
    with args.output.open("x") as stream:
        print(json.dumps(report, indent=2), file=stream)
