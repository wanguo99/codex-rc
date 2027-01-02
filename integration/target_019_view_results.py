"""Certify the selected WebKit probes without publishing raw TAP errors or private reports."""

import argparse
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group
import load_results
from rollup import identity, tls_files
from scripts.build.common import digest
from target_019_layout import PINS, selected
from target_019_layout_results import exact
import target_019_view as upload
import target_019_view_controls as controls
import target_019_view_pending as pending
import target_019_view_tail as tail
import upload_018_results as previous

BASE = ROOT / "docs/acceptance"
INPUTS = list(product("AC", ("clients", "uploads"), ("webkit",), ("desktop", "touch")))
DEVICES = ("desktop", "mobile")


def proof(number, group):
    data = json.loads((BASE / number / "matrix.json").read_bytes())
    exact(data["batch"], PINS[number][1])
    return data["groups"][group]


def certify(matrix, source, group):
    require(group in ("A", "C"), "Wrong upload group")
    target, receipt = checked_group(matrix, source, group)
    exact(receipt, proof("019", group))
    return receipt, tls_files(target / "frontend/dist")


def console(events):
    """Record temporal neighbours only, never console bodies or request data."""
    last = {}
    nearby = []
    for ms, device, kind, *vals in events:
        if kind == "response" and vals[1] >= 400:
            last[device] = (ms, *vals)
        if kind == "console":
            item = last.get(device)
            nearby.append(
                [ms, device, item[1], item[2], ms - item[0]] if item and ms - item[0] <= 100 else [ms, device]
            )
    return nearby


def attachments(folder, matrix):
    run = json.loads((folder / "run.json").read_bytes())
    exact(run["inputs"], [list(key) for key in INPUTS])
    exact(run["tools"]["target_019_view.py"], digest(Path(upload.__file__)))
    exact(digest(Path(upload.__file__).with_name("upload_018_probe.mjs")), upload.OBSERVER)
    exported = bound(
        previous.export,
        BATCH=PINS["019"][1],
        fixed=lambda: selected("019"),
        certified=certify,
        ledger=bound(previous.ledger, REGISTRY=upload.TRACED),
    )
    rows = exported(matrix, [folder])
    for key, row in zip(INPUTS, rows, strict=True):
        exact(identity(row), key)
        log = folder / "private" / ("-".join(key) + ".trace")
        exact(digest(log), row["traceSha256"])
        row.update(
            console=console(json.loads(log.read_bytes())),
            runner=run["tools"]["target_019_view.py"],
            observer=upload.OBSERVER,
        )
    return rows


def sample(report, reading):
    require(report.keys() == {"distance", "samples"} and len(report["samples"]) == 40, "Expected 40 frames")
    distance = report["distance"]
    require(type(distance) in (float, int) and math.isfinite(distance), "Invalid gap")
    exact(reading["followed"], distance < 4)
    for gap, height, top, view in report["samples"]:
        require(
            all(type(n) in (float, int) and math.isfinite(n) for n in (gap, height, top, view))
            and height >= view > 0
            and abs(height - top - view - gap) < 0.00001,
            "Invalid geometry",
        )


def diagnose(lines):
    require(len(lines) == 4, "Missing reading control")
    results = {}
    for i, device in enumerate(DEVICES):
        distance, summary = lines[2 * i : 2 * i + 2]
        require(distance.startswith(b"DISTANCE "), "Missing distance")
        measurement = json.loads(distance[9:])
        data = json.loads(summary)
        reading = load_results.fields(data["reading"], load_results.NUMERIC["reading"])
        exact(data, dict(engine="webkit", device=device, reading=reading))
        sample(measurement, reading)
        require(
            reading["jumped"] is False
            and reading["ordered"] is reading["cursor"] is True
            and 0 <= reading["drift"] <= 3
            and reading["beforeJump"] == 2
            and 2 <= reading["getCount"] <= 3
            and reading["duplicates"] == reading["gaps"] == 0,
            "Changed reading control",
        )
        results[device] = dict(reading=reading, **measurement)
    return results


def timeline(folder, matrix):
    tail.assembly(matrix)
    original = git(ROOT, "show", selected("019")[FE] + ":rust-frontend/" + tail.TEST)
    fixtures = {"stock": tail.DRIVER, "after": sha256(tail.after(original)).hexdigest()}
    summary = json.loads((folder / "inputs.json").read_bytes())
    require(re.fullmatch("[a-f0-9]{32}", summary["attempt"]), "Wrong attempt")
    meta = dict(
        batch=PINS["019"][1],
        frontend=selected("019")[FE],
        tool=digest(Path(tail.__file__)),
        runner=digest(Path(tail.lab.__file__)),
        attempt=summary["attempt"],
    )
    exact(summary, dict(meta, inputs=tail.ORDER))
    records = [json.loads(line) for line in (folder / "results.jsonl").read_bytes().splitlines()]
    for index, (row, (mode, group)) in enumerate(zip(records, tail.ORDER, strict=True), 1):
        build = proof("019", group)
        log = folder / str(index) / (group + "-timeline-webkit.log")
        lines = log.read_bytes().splitlines()
        if mode == "stock":
            result = load_results.timeline([json.loads(line) for line in lines], "webkit")
        else:
            result = diagnose(lines)
        code = int(any(not entry["reading"]["followed"] for entry in result.values()))
        require(type(row["seconds"]) in (int, float) and row["seconds"] > 0, "Invalid elapsed time")
        exact(
            row,
            dict(
                meta,
                index=index,
                mode=mode,
                group=group,
                job="timeline",
                engine="webkit",
                exit=code,
                fixture=fixtures[mode],
                web=build["frontendSha256"],
                run=build["run"],
                log=digest(log),
                seconds=row["seconds"],
            ),
        )
        row["result"] = result
    return records


def isolated(folder, *, observe=False):
    fixture = pending if observe else controls
    scripts = pending.scripts() if observe else controls.SCRIPTS
    rows = [json.loads(line) for line in (folder / "results.jsonl").read_bytes().splitlines()]
    attempt = rows[0]["attempt"]
    require(re.fullmatch("[a-f0-9]{32}", attempt), "Wrong control ID")
    for row, ((number, group), name) in zip(rows, product(controls.TARGETS, fixture.SUITES), strict=True):
        log = folder / (number + group + "-" + name.split("/")[-1] + ".log")
        receipt = proof(number, group)
        code = row["exit"]
        require(type(code) is int and code in (0, 1), "Invalid TAP exit")
        exact(
            row,
            dict(
                attempt=attempt,
                engine="webkit",
                candidate=number,
                group=group,
                batch=PINS[number][1],
                run=receipt["run"],
                web=receipt["frontendSha256"],
                fixture=selected("019")["main"],
                runner=digest(Path(fixture.__file__)),
                suite=name,
                script=scripts[name],
                log=digest(log),
                exit=code,
                tap=fixture.record(name, log.read_text(), code),
            ),
        )
        row["issues"] = ["INT-059"] if name == "workspace/reading" else ["INT-029", "INT-076"]
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("kind", choices=["webkit", "tail", "controls", "pending"])
    for arg in ("matrix", "folder", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    folder = args.folder.resolve(strict=True)
    if args.kind in ("controls", "pending"):
        rows = isolated(folder, observe=args.kind == "pending")
    else:
        collect = {"webkit": attachments, "tail": timeline}[args.kind]
        rows = collect(folder, args.matrix.resolve(strict=True))
    with args.output.open("x") as stream:
        for row in rows:
            print(json.dumps(row, separators=(",", ":"), allow_nan=False), file=stream)
