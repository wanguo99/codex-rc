"""Separate pre-write reads, target readbacks and fixture verification on 022."""

from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
from pathlib import Path

from batch import ROOT, read_pins, require
from decision_022 import ID, LOCK
from replay import FIELDS
import replay_evidence
import replay_trace
from scripts.build.common import digest

SOURCE = ROOT / "docs/acceptance/022/order"
SLOTS = {
    "confirm": ("B", "ranks-confirm", "chromium", "touch"),
    "receipts": ("BD", "ranks-reads", "chromium", "desktop"),
    "files": ("B", "uploads prompts-current ranks-seen", "chromium", "desktop touch"),
    "reads-c": ("C", "ranks-reads", "chromium firefox", "desktop"),
}


def windows(events):
    """Count starts by wire order, including requests with failed responses."""
    groups = [[]]
    for event in replay_trace.check(events):
        _, page, kind, *value = event
        if page == 1 and kind == "request":
            if value[1] == "H114":
                groups.append([])
            elif value[1] == "H073":
                groups[-1].append(value[0])
    return groups


def summary(row, events):
    case = row["case"]
    requests = {r[3]: r[4] for r in replay_trace.check(events) if r[2] == "request"}
    counts = Counter((requests[e[3]], e[4]) for e in events if e[2] == "response")
    responses = [
        [k, status, n] for (k, status), n in sorted(counts.items()) if k in {"H073", "H096", "H101", "H114"}
    ]
    result = dict(status=row["state"], responses=responses)
    if row["state"] != "passed" or case == "clients":
        return result
    tags = set(row["checks"])
    if case == "ranks-reads":
        groups = windows(events)
        require(len(groups) == 14 and counts["H114", 200] == 13, "Expected 13 successful writes")
        result.update(initial=len(groups[0]), readbacks=list(map(len, groups[1:])))
        require(
            result["readbacks"] == [2] * 13
            and all(f"INT.ranks.reads.W09-{i}.1.1.1.1.1" in tags for i in range(226, 239)),
            "Missing mutation evidence",
        )
    elif case == "ranks-confirm":
        writes = [e for e in events if e[1:3] == [1, "request"] and e[4] == "H114"]
        require(writes, "Missing final write")
        last = writes[-1]
        sides = windows(events)[-1]
        require(
            {
                "INT.ranks.confirmed",
                "INT.ranks.last.200.0213.0213.0213",
                "INT.ranks.revision.1-1.1-1.3-2.3-2.1",
            }
            <= tags
            and len(sides) == 4,
            "Wrong final readback",
        )
        tail = [
            e
            for e in events[events.index(last) :]
            if e[2] in {"request", "response", "failed"} and e[3] in {last[3], *sides}
        ]
        require(len(tail) == 10 and tail[1][2:] == ["failed", last[3]], "Missing dropped response")
        # The in-page verification must not begin until both product reads have succeeded.
        for ids, phase in ((sides[:2], tail[2:6]), (sides[2:], tail[6:])):
            requests = {e[3] for e in phase if e[2] == "request"}
            returned = {e[3] for e in phase if e[2] == "response" and e[4] == 200}
            require(requests == returned == set(ids), "Readbacks crossed verification boundary")
        result.update(tail=tail)
    elif case == "uploads":
        require(
            {
                "INT-008.staged",
                "INT-008.staging.image",
                "INT-008.staging.file",
                "W16-228",
                "W16-229",
                "W16-230",
                "FE11.uploads.native",
            }
            <= tags,
            "Incomplete upload observation",
        )
    elif case == "prompts-current":
        require(
            {"W15-158.direct", "W15-131.recheck", "W15-165.followup1", "W15-165.followup2"} <= tags,
            "Missing prompt check",
        )
    else:
        require(case == "ranks-seen" and "W09-215" in tags, "Unexpected case")
    return result


def review(root):
    config = ROOT / "integration/batches/022.json"
    runs, rows = replay_evidence.verified(
        SOURCE, read_pins(config), root / "matrix", (root / name for name in SLOTS)
    )
    require(
        digest(config) == LOCK
        and runs["pins"] == read_pins(config)
        and runs["batch"] == ID
        and runs["attempts"].keys() == SLOTS.keys(),
        "Wrong input",
    )
    data = {}
    for name, (groups, cases, engines, views) in SLOTS.items():
        r = runs["attempts"][name]
        require(
            r["journal"] == digest(root / name / "attempts.jsonl")
            and r["source"] == digest(root / name / "run.json"),
            "Changed run",
        )
        items = [x for x in rows if x["attempt"] == r["attempt"]]
        want = list(product(groups, ["clients", *cases.split()], engines.split(), views.split()))
        require(
            [tuple(item[k] for k in FIELDS) for item in items] == want and len(items) == r["count"],
            "Incomplete input",
        )
        data[name] = {}
        for row in items:
            label = "-".join(row[k] for k in FIELDS)
            trace = root / name / "private" / (label + ".trace")
            require(
                r["batch"] == ID
                and digest(trace) == row["trace"]
                and digest(trace.with_suffix(".out")) == row["raw"],
                "Changed private trace",
            )
            data[name][label] = summary(row, json.loads(trace.read_bytes()))
    require(sum(map(len, data.values())) == len(rows), "Extra input")
    return data


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    results = review(args.root)
    path = SOURCE / "timing.json"
    if args.export:
        with path.open("x") as output:
            print(json.dumps(results, indent=2), file=output)
    require(results == json.loads(path.read_bytes()), "Changed observations")
    counts = Counter(v["status"] for slot in results.values() for v in slot.values())
    print(counts)
    raise SystemExit(int(set(counts) != {"passed"}))
