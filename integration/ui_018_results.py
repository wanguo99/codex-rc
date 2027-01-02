"""Rebuild the redacted 018 UI ledger from complete local attempts, including failures."""

import argparse
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
from scripts.build.common import digest
from ui_018 import ACCESS, counts, tap_totals, ORIGINAL_SHARED, SUITES
from quality_018 import TASKS, MODULES
from verify_matrix import checked

UI = ("ui-switch", "ui-shared", "ui-focus", "ui-viewport")
QUALITY = {
    "quality": (*TASKS, "terminal", *MODULES),
    "quality-vite": (TASKS[-1],),
    "quality-recheck": (TASKS[0], TASKS[-1]),
}
SWITCH = "revision streams writes errors foreign privateEntries previousCached previousResourceSeen controlled".split()


def keys(name, *, archived=True):
    if name in QUALITY:
        return [
            [g, job, "python" if job in MODULES else "chromium", "fixture"]
            for g in "AB"
            for job in QUALITY[name]
            if g == "A" or job not in MODULES
        ]
    if name == "ui-switch":
        return [["AB", "switch", "chromium", "desktop"]]
    groups = "AB" if name == "ui-shared" else "B"
    suite = ORIGINAL_SHARED if name == "ui-shared" and archived else SUITES[name[3:]]
    return [[g, case, "chromium", "fixture"] for g in groups for case in suite]


def switch_proof(log, matrix):
    entries = [json.loads(line) for line in log.read_bytes().splitlines() if line.startswith(b"{")]
    require(len(entries) == 3, "Incomplete switch")
    out = []
    for i, (group, data) in enumerate(zip("ABA", entries, strict=True)):
        require(data["step"] == i and data["group"] == group and data["ok"] is True, "Wrong switch")
        require(all(type(data[k]) is int for k in SWITCH[:6]), "Invalid counter")
        require(
            data["revision"] == i and data["writes"] == (2, 3, 3)[i] and data["streams"] == 2 * (i + 1),
            "Unexpected writes or stream",
        )
        require(
            data["controlled"] is True
            and data["previousCached"] is bool(i)
            and data["previousResourceSeen"] is False
            and all(data[k] == 0 for k in SWITCH[3:6]),
            "Unexpected cached resource",
        )
        require(re.fullmatch(r"[0-9.]+", data["version"]), "Unknown version")
        out.append(
            dict(
                group=group,
                web=matrix["groups"][group]["frontendSha256"],
                version=data["version"],
                step=i,
                **{k: data[k] for k in SWITCH},
            )
        )
    return out


def accessibility(raw, group):
    scans = [json.loads(line) for line in raw.splitlines() if line.startswith(b"{")]
    count = {"A": 10, "B": 13}[group]
    require(
        len({r["name"] for r in scans}) == len(scans) == count
        and all(r["violations"] == [] and isinstance(r["incomplete"], list) for r in scans),
        "Missing or invalid accessibility results",
    )
    return {"screens": count, "violations": 0, "manualReview": sum(bool(r["incomplete"]) for r in scans)}


def collect(base, name, matrix, pins):
    folder = base / name
    run = checked(folder / "run.json")
    corrected = name == "ui-corrected"
    if corrected:
        name = "ui-shared"
        require(run["driver"] == digest(ROOT / "integration/ui_018.py"), "Wrong corrected driver")
    request = keys(name, archived=not corrected)
    require(
        run["inputs"] == request
        and run["batch"] == matrix["batch"]
        and run["pins"] == pins
        and run["phase"] == "complete",
        "Wrong run",
    )
    require(
        re.fullmatch("[a-f0-9]{32}", run["attempt"]) and re.fullmatch("[a-f0-9]{64}", run["driver"]),
        "Unknown source",
    )
    for group in set("".join(k[0] for k in request)):
        for field in ("run", "frontendSha256"):
            require(run["groups"][group][field] == matrix["groups"][group][field], "Changed candidate")
    events = list(map(json.loads, (folder / "attempts.jsonl").read_bytes().splitlines()))
    require(len(events) == 2 * len(request), "Truncated journal")
    rows = []
    for key, start, row in zip(request, events[::2], events[1::2], strict=True):
        for event in (start, row):
            require(
                [event[k] for k in ("group", "case", "engine", "view")] == key
                and event["attempt"] == run["attempt"],
                "Mismatched action",
            )
        require(start["state"] == "started" and type(row["exit"]) is int, "Missing start or exit")
        g, case, engine, view = key
        item = dict(group=g, case=case, engine=engine, view=view, exit=row["exit"])
        passed = row["exit"] == 0
        if case == "switch":
            log = folder / "switch.log"
            proof = switch_proof(log, matrix)
            require(
                row["steps"] == [{k: v for k, v in p.items() if k not in SWITCH} for p in proof],
                "Changed switch receipt",
            )
            item.update(steps=proof)
        elif name in UI:
            log = folder / g / (Path(case).stem + ".log")
            if corrected:
                stats = counts(log.read_bytes(), row["exit"], case, g)
            else:
                stats = tap_totals(log.read_bytes(), row["exit"])
            passed = stats.pop("passed")
            if corrected and case == ACCESS and passed:
                item["accessibility"] = accessibility(log.read_bytes(), g)
            test = digest(folder / g / "src/frontend/tests" / case)
            require(row["test"] == test and all(row[k] == v for k, v in stats.items()), "Altered TAP report")
            item.update(test=test, **stats)
        else:
            log = folder / g / (case.replace(":", "-") + ".log")
            require(type(row["elapsedMs"]) is int and row["elapsedMs"] >= 0, "Missing duration")
            item.update(elapsedMs=row["elapsedMs"])
        require(
            digest(log) == row["log"] and row["state"] == ("passed" if passed else "failed"),
            "Log or exit mismatch",
        )
        rows.append(dict(**item, log=row["log"], passed=passed))
    require(run["state"] == ("finished" if all(r["passed"] for r in rows) else "failed"), "Wrong summary")
    return dict(name=name, attempt=run["attempt"], driver=run["driver"], rows=rows)


def export(base):
    matrix = checked(ROOT / "docs/acceptance/018/matrix.json")
    pins = read_pins(ROOT / "integration/batches/018.json")
    attempts = [collect(base, n, matrix, pins) for n in (*UI, *QUALITY)]
    require(len({r["attempt"] for r in attempts}) == len(attempts), "Reused attempt")
    result = dict(pins=pins, batch=matrix["batch"], attempts=attempts)
    original = ROOT / "docs/acceptance/018/ui.json"
    require(
        digest(original) == "21c208a6727146c3a884a43b30273f9c18b87ca7de980a2fba8d3d2fb3bbd8b7"
        and result == checked(original),
        "Historical export only. Use --corrected for the new shared suite.",
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--corrected", action="store_true")
    args = cli.parse_args()
    if args.corrected:
        matrix = checked(ROOT / "docs/acceptance/018/matrix.json")
        pins = read_pins(ROOT / "integration/batches/018.json")
        summary = collect(args.source, "ui-corrected", matrix, pins)
        result = dict(batch=matrix["batch"], pins=pins, attempt=summary)
    else:
        result = export(args.source)
    with args.destination.open("x") as out:
        print(json.dumps(result, indent=2), file=out)
    if args.corrected and not all(r["passed"] for r in summary["rows"]):
        raise SystemExit(1)
