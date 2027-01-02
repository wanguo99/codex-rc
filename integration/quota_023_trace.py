"""Verify the H064 body failure after headers and separate history from the first send receipt."""

from argparse import ArgumentParser
import json
from pathlib import Path

from batch import require
import quota_023 as nav
import receipt_023 as receipt
from scripts.build.common import digest


def project(events):
    selected = {}
    for ts, device, kind, *values in nav.replay_trace.check(events):
        if kind not in {"request", "response", "failed"}:
            continue
        key = device, values[0]
        if kind == "request" and values[1] in {"H064", "H096", "H108"}:
            selected[key] = dict(device=device, seq=values[0], route=values[1], start=ts)
        elif key in selected and kind == "response":
            selected[key].update(status=values[1], headers=ts)
        elif key in selected and kind == "failed":
            selected[key]["failed"] = ts
    return list(selected.values())


def quota_phases(rows, events):
    # The page counter stops at reloadStarted. The outer observer spans both documents.
    sockets = [r[3] for r in rows if r[2] == "socket"]
    closes = [r[3] for r in rows if r[2] == "close"]
    reads = [r[3] for r in rows if r[2] == "request" and r[4] == "H064"]
    reload = events["reloadStarted"]
    require(
        reload in (0, 1) and events["installed"] == 1 + reload and events["pagehide"] == reload,
        "Unexpected document lifecycle",
    )
    require(
        len(sockets) == events["connections"] + reload == 2 + reload
        and closes == sockets[:-1]
        and events["disconnected"] == 1,
        "Unmatched socket lifecycle",
    )
    require(
        len(reads) == events["quotaReads"] + reload and sockets[0] < reads[0] < sockets[1],
        "Unexpected H064 count",
    )
    if reload:
        require(
            len(reads) == 3 and sockets[1] < reads[1] < sockets[2] < reads[2], "Missing per-document request"
        )
    else:
        require(len(reads) == 1, "Repeated request before timeout")
    return dict(
        sockets=sockets,
        closed=closes,
        original=reads[: events["quotaReads"]],
        afterReload=reads[events["quotaReads"] :],
    )


def gather(run):
    logs = run / "firefox" / "private"
    doc = receipt.DOC / "quota"
    published = receipt.reader.load(doc / "runs.json")
    private = receipt.reader.load(run / "firefox" / "run.json")
    require(
        private["batch"] == published["batch"] == receipt.ID
        and private["tools"]["quota_023.py"] == digest(Path(nav.__file__))
        and private["tools"]["navigation_019.py"] == digest(Path(nav.history.__file__))
        and published["attempts"]["firefox"]["source"] == digest(run / "firefox" / "run.json"),
        "Unexpected attempt",
    )
    rows = []
    for item in map(json.loads, (doc / "paired.jsonl").read_text().splitlines()):
        if item["case"] == "clients":
            continue
        case, view = item["case"], item["view"]
        trace = logs / f"B-{case}-firefox-{view}.trace"
        raw = trace.with_suffix(".out")
        require(
            digest(raw) == item["raw"]
            and digest(trace) == item["trace"]
            and item["attempt"] == private["attempt"],
            "Wrong trace",
        )
        report = receipt.reader.load(raw)
        raw_events = receipt.reader.load(trace)
        requests = project(raw_events)
        by_route = {k: [r for r in requests if r["route"] == k] for k in ("H064", "H096", "H108")}
        events = report["events"]
        require(
            len(by_route["H096"]) == events["confirmedSend"] == 1,
            "Inconsistent request counts",
        )
        first = by_route["H064"][0]
        require(
            first["status"] == 200
            and first["headers"] <= first["failed"]
            and events["limitsInterrupted"] == 1,
            "Expected interrupted body",
        )
        require(nav.history.assess(item, report) == (item["state"] == "passed"), "Additional checks disagree")
        rows.append(
            dict(
                case=case,
                view=view,
                attempt=private["attempt"],
                state=item["state"],
                requests=requests,
                quota=quota_phases(raw_events, events),
                historyAfterReceipt=sum(
                    r["start"] > by_route["H096"][0]["headers"] for r in by_route["H108"]
                ),
                serviceChecks=len(report["serviceChecks"]),
            )
        )
    require(
        [(r["case"], r["view"]) for r in rows] == [(c, v) for c in nav.CASES for v in ("desktop", "touch")],
        "Missing input",
    )
    return rows


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("run", type=Path)
    cli.add_argument("--export", action="store_true")
    a = cli.parse_args()
    rows = gather(a.run)
    receipt.output(receipt.DOC / "quota" / "requests.json", rows, a.export)
    for r in rows:
        print(r["case"], r["view"], r["state"], r["historyAfterReceipt"], r["serviceChecks"])
