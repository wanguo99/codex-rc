"""Retain failed touch trials. Bind each sanitized preflight to raw request IDs and actual ordering."""

import argparse
import json
from pathlib import Path

from batch import ROOT, require
from catalog_recheck import batch_details
from catalog_recheck_batch import validate
from scripts.build.common import digest
from verify_matrix import checked

BASE = ROOT / "docs/acceptance/018"


def before_submit(trace):
    reads = {"H045", "H070", "H067"}
    events = [e for e in trace if len(e) == 5 and e[2] in {"request", "response"}]
    post = next(i for i, e in enumerate(events) if e[2] == "request" and e[4] == "H081")
    indices = [i for i, e in enumerate(events[:post]) if e[2] == "request" and e[4] in reads][-3:]
    require([events[i][-1] for i in indices] == ["H045", "H070", "H067"], "Incomplete preflight")
    refs = []
    for i in [*indices, post]:
        start, pg, _, n, case = events[i]
        replies = [(j, event) for j, event in enumerate(events) if event[1:4] == [pg, "response", n]]
        require(pg == events[post][1] and len(replies) == 1, "Ambiguous receipt")
        j, (end, _, _, _, status) = replies[0]
        require(
            j > i and (i == post or j < post) and status == 200 and start <= end, "Late or failed preflight"
        )
        require(not refs or refs[-1]["end"] <= start, "Overlapping preflight")
        refs.append(dict(id=n, call=case, start=start, end=end, status=status))
    return refs


def collect(home):
    controls = []
    for suite in ("catalog-check", "create-check", "create-bound"):
        index = checked(BASE / suite / "runs.json")
        for line, raw in enumerate((BASE / suite / "paired.jsonl").read_bytes().splitlines(), 1):
            row = json.loads(raw)
            group, case, engine, view = [row[k] for k in ("group", "case", "engine", "view")]
            (name,) = [k for k, d in index["attempts"].items() if d["attempt"] == row["attempt"]]
            root = home / name / "private"
            key = (group, case, engine, view)
            if case == "catalog-round" and name in ("observed-touch", "held-touch"):
                data = batch_details(root, key, True)
                require(
                    row["state"] == "passed" and all(validate(s) for s in data["stages"]), "Unverified gate"
                )
            elif group == "D" and engine == "firefox" and case in ("creation-receipts", "creation-window"):
                trace = root / ("-".join(key) + ".trace")
                require(digest(trace) == row["trace"], "Unmatched trace")
                data = before_submit(checked(trace))
            else:
                continue
            controls.append(
                dict(
                    suite=suite,
                    line=line,
                    name=name,
                    state=row["state"],
                    case=case,
                    engine=engine,
                    group=group,
                    proof=data,
                )
            )
    require(len(controls) == 13, "Unexpected controls")
    return controls


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("home", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    rows = collect(a.home)
    with a.out.open("x") as stream:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=stream)
