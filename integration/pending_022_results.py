"""Rebuild both 022 pages' H091 observations and compare each input to its frozen 019 counterpart."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT, require
from message_states import unique
import pending_022 as lab
from preflight_probe_report import exact
from replay import FIELDS
from scripts.build.common import digest

HISTORY = {
    "pending": "70fe3c1c5c4e48e71e343d0c89ec64f666079a2549915c59c18c671436711ecd",
    "decision-069": "adcf85155f5bce1402ea81974276aba07a0a90e37c272366e4a6166ad61a65c7",
}


def baseline():
    comparisons = {}
    for title, checksum in HISTORY.items():
        path = ROOT / f"docs/acceptance/019/{title}.json"
        require(digest(path) == checksum, "Changed 019 evidence")
        attempt = json.loads(path.read_bytes(), object_pairs_hook=unique)["attempts"][-1]
        for row in attempt["rows"]:
            if (row["case"] == "original") != (title == "pending"):
                continue
            slot = tuple(row[k] for k in FIELDS)
            require(slot not in comparisons, "Repeated historical input")
            comparisons[slot] = (attempt["attempt"], row)
    require(set(comparisons) == set(lab.inputs("A") + lab.inputs("B")), "Missing historical input")
    return comparisons


def changed(row, prior):
    require(row["script"] == prior["script"], "Changed historical case")
    fields = []
    for key in ("state", "exit", "tap", "lines"):
        if row.get(key) != prior.get(key):
            fields.append(key)
    for label, now, before in zip(
        ("desktop", "phone") if "observations" in prior else (),
        row.get("observations", []),
        prior.get("observations", []),
        strict=True,
    ):
        require(len(dict(now["reads"])) == len(now["reads"]), "Repeated H091 response")
        for key in sorted(now.keys() | before.keys()):
            if json.dumps(now.get(key), sort_keys=True) != json.dumps(before.get(key), sort_keys=True):
                fields.append(label + "." + key)
    return fields


def collect(folder, group, meta, comparisons):
    source = folder / "run.json"
    ledger = folder / "attempts.jsonl"
    require(source.resolve() == source and ledger.resolve() == ledger, "Linked evidence")
    run = json.loads(source.read_bytes(), object_pairs_hook=unique)
    records = iter(json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines())
    attempt = run["attempt"]
    require(re.fullmatch("[0-9a-f]{32}", attempt), "Wrong attempt")
    keys = lab.inputs(group)
    rows = []
    for key in keys:
        label = dict(zip(FIELDS, key, strict=True))
        header = dict(label, attempt=attempt, phase="probe")
        exact(next(records, None), dict(header, state="started"), "Missing start")
        end = next(records, {})
        fields = lab.receipt(folder, label["case"], end.get("exit"))
        exact(end, dict(header, **fields), "Changed TAP or counters")
        old_attempt, prior = comparisons[key]
        rows.append(dict(label, **fields, reference=old_attempt, changedSince019=changed(fields, prior)))
    require(next(records, None) is None, "Extra input")
    state = "finished" if all(row["state"] == "passed" for row in rows) else "failed"
    exact(run, dict(meta, state=state, phase="complete", inputs=keys, attempt=attempt), "Wrong run or inputs")
    return dict(
        attempt=attempt,
        group=group,
        state=state,
        source=digest(source),
        journal=digest(ledger),
        preparation=digest(folder / "prepare.log"),
        rows=rows,
    )


def export(matrix, first, second):
    lab.scripts()
    comparisons = baseline()
    runs, groups, fixtures = [], {}, {}
    common = None
    for group, folder in (("A", first), ("B", second)):
        _, meta = lab.source(matrix, group)
        runs.append(collect(folder, group, meta, comparisons))
        groups[group] = meta.pop("groups")[group]
        fixtures[group] = meta.pop("fixtures")
        if common is None:
            common = meta
        exact(meta, common, "Mixed candidates")
    require(runs[0]["attempt"] != runs[1]["attempt"], "Repeated attempt")
    return dict(
        common,
        groups=groups,
        fixtures=fixtures,
        attempts=runs,
        history=HISTORY,
        reader=digest(Path(__file__)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "first", "second", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    report = export(args.matrix.resolve(strict=True), args.first.absolute(), args.second.absolute())
    with args.output.open("x") as out:
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False), file=out)
    raise SystemExit(int(any(r["state"] != "finished" for r in report["attempts"])))
