"""Recompute 018 upload verdicts and release only typed observations from the selected run."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from batch import ROOT, require
from candidate_controls import bound
from evidence import checked_group, context
from replay_trace import check
from rollup import identity, tls_files
from scripts.build.common import digest
from upload_018 import SCENARIOS, assess, fixed
import upload_recheck_results as receipts

BATCH = "6a8307a74bd44900a0c20c5c0cc4cd73"
RUNNER = "4e02a9e9169a645aacea633bdcab23ff50272b664c065101434e6460c0045db4"
REGISTRY = "7b7c6afa58662ae51bd20316c0cc9a170ac8a237a7c932b942861d1c23b5749a"
ROUTES = {"H027", "H045", "H067", "H086", "H096", "H101"}


def ledger(folder, run):
    require(run["phase"] == "complete" and run["state"] in ("finished", "failed"), "Incomplete probe")
    require(
        run["runner"] == run["tools"]["replay.py"]
        and re.fullmatch("[0-9a-f]{64}", run["runner"])
        and run["tools"]["upload_018.py"] == RUNNER
        and all(g["trace"] is True and g["registry"] == REGISTRY for g in run["groups"].values()),
        "Review changed upload driver",
    )
    label = "base-results.jsonl" if run["state"] == "failed" else "results.jsonl"
    paths = list(folder.glob("*results.jsonl"))
    require(paths == [folder / label] and not paths[0].is_symlink(), "Wrong or ambiguous raw result")
    return [json.loads(line) for line in paths[0].read_bytes().splitlines()]


def correlate(trace, http):
    """Bind the per-action report to the suffix of the page-wide request stream."""
    count = sum(status is None for _, _, status in trace)
    hits = [
        ((device, ident), label)
        for _, device, op, ident, *data in http
        if op == "request" and (label := data[0]) in {"H027", "H086", "H096", "H101"}
    ]
    ids = {key: (n, label) for n, (key, label) in enumerate(hits[-count:])}
    actual = [
        [*ids[device, ident], data[0] if op == "response" else None]
        for _, device, op, ident, *data in http
        if op in ("request", "response") and (device, ident) in ids
    ]
    require(count and actual == trace, "Action and whole-page traces disagree")


def fields(obj, numbers, flags=()):
    require(isinstance(obj, dict) and obj.keys() <= set(numbers) | set(flags), "Unexpected observation")
    for name, value in obj.items():
        if name in flags:
            require(type(value) is bool, "Expected boolean flag")
        else:
            require(type(value) is int and value >= 0, "Expected non-negative counter")
    return obj


def details(report):
    result = receipts.details(report)
    if "landing" in report:
        result["landing"] = fields(
            report["landing"],
            ("starts", "steers", "interrupts", "saved", "exact", "temporary", "moved"),
            ("protected", "verified"),
        )
    if "attachment" in report:
        page = dict(report["attachment"])
        selected = page.pop("selected")
        require(
            isinstance(selected, list) and all(type(i) is int and i in range(3) for i in selected),
            "Unexpected target code",
        )
        errors = []
        for observed in page.pop("errors"):
            error = dict(observed)
            kind = error.pop("kind")
            require(kind in ("resize", "load", "other"), "Unknown page error")
            errors.append(dict(fields(error, ("ms", "after"), ("afterImage",)), kind=kind))
        layout = [fields(row, ("width", "height", "overflow"), ("onScreen",)) for row in page.pop("layout")]
        result["attachment"] = dict(
            fields(page, ("requested", "chosen", "retry", "uploads"), ("cancelled",)),
            selected=selected,
            errors=errors,
            layout=layout,
        )
    return result


def wire(events, row):
    ids = {}
    terminals = {}
    http = []
    for event in check(events, successful=row["passed"]):
        _, device, name, *values = event
        if name not in ("request", "response", "failed"):
            continue
        key = (device, values[0])
        if name == "request" and values[1] in ROUTES:
            ids[key] = values[1]
        if key in ids:
            http.append(event)
            if name != "request":
                terminals[key] = values[1] if name == "response" else "failed"
    if row["case"] != "clients" and row["passed"]:
        if row["case"] == "uploads":
            files = [422, 201, 201, 409, 201, 201, 409, "failed", row["attachment"]["retry"]]
            posts = [200]
        else:
            correlate(row["trace"], http)
            files = (
                [] if row["case"] == "settled-control" else [401 if row["case"] == "settled-upload" else 201]
            )
            posts = [200] if row["case"].startswith("live-") else []
        expected = [("H101", status) for status in files] + [("H096", status) for status in posts]
        actual = [(label, terminals.get(k)) for k, label in ids.items() if label in ("H101", "H096")]
        require(expected == actual, "Transport receipt does not substantiate upload verdict")
    result = {"events": dict(Counter(entry[2] for entry in events))}
    if row["case"] != "clients":
        result["http"] = http
    return result


def certified(matrix, source, group):
    require(group in tuple("ABCD"), "Unrecognized group")
    target, proof = checked_group(matrix, source, group)
    published = ROOT / "docs/acceptance/018/matrix.json"
    if published.is_file():
        fixed_matrix = json.loads(published.read_bytes())
        require(
            fixed_matrix["batch"] == BATCH and fixed_matrix["groups"][group] == proof,
            "Unexpected public evidence",
        )
    return proof, tls_files(target / "frontend/dist")


def export(matrix, folders):
    pins = fixed()
    source = context(matrix, pins)
    require(source[0]["batch"] == BATCH, "Wrong 018 assembly")
    builds = {}
    observed = bound(receipts.observations, CASES=SCENARIOS, ledger=ledger, assess=assess, details=details)
    seen = set()
    rows = []
    for folder in folders:
        run = json.loads((folder / "run.json").read_bytes())
        for group in run["groups"]:
            if group not in builds:
                builds[group] = certified(matrix, source, group)
        require(run["attempt"] not in seen, "Repeated execution")
        seen.add(run["attempt"])
        terminal = [json.loads(line) for line in (folder / "attempts.jsonl").read_bytes().splitlines()[1::2]]
        for row, journal in zip(observed(folder, pins, BATCH, builds), terminal, strict=True):
            path = folder / "private" / ("-".join(identity(row)) + ".trace")
            if path.exists():
                events = json.loads(path.read_bytes())
                require(
                    journal["traceSha256"] == digest(path) and journal["events"] == len(events),
                    "Changed trace or event count",
                )
                row.update(wire(events, row), traceSha256=journal["traceSha256"])
            else:
                require(not row["passed"] and "traceSha256" not in journal, "Missing trace")
            rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    rows = export(args.matrix.resolve(strict=True), args.folders)
    with args.output.open("x") as stream:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=stream)
