"""Recompute the 010 two-client trials from private logs, or verify their public receipts offline."""

import argparse
from itertools import product
import json
from pathlib import Path
import re

from batch import ROOT, require
import candidate_completion as lab
import completion
import completion_groups_results as group_results
import completion_results as a_results
from scripts.build.common import digest
from verify_matrix import checked

A_PROFILES = tuple("-".join(p) for p in product("A", lab.paired.ENGINES, lab.groups.VIEWS))


def a_header(public):
    proof = public["groups"]["A"]
    return dict(
        number=lab.NUMBER,
        group="A",
        batch=lab.BATCH,
        pins=lab.PINS,
        tools=completion.tools(),
        scope="python-source",
        run=proof["run"],
        web=proof["frontendSha256"],
    )


def strict_equal(actual, expected):
    require(
        json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Changed source or unexpected public fields",
    )


def verify_entry(label, row):
    group, engine, view = label.split("-")
    # A and B stage precisely the same Python observer and pair with different Web assets.
    fixture = "B" if group == "A" else group
    steps = [item["id"] for item in group_results.field_checks(fixture, view)]
    require(
        re.fullmatch("[0-9a-f]{64}", row["log"])
        and type(row["exit"]) is int
        and (-127 if group != "A" else 0) <= row["exit"] <= 255
        and row["passed"] is (row["exit"] == 0)
        and type(row["assets"]) is bool
        and row["checks"] == steps[: len(row["checks"])]
        and ("browser" not in row or row["browser"] == group_results.VERSIONS[engine]),
        "Invalid browser or result",
    )
    expected = {k: row[k] for k in ("log", "exit", "assets", "passed", "checks")}
    if group == "A":
        expected.update(engine=engine, view=view)
    if row["passed"]:
        require(row["assets"] and row["checks"] == steps, "Missing completion steps")
        expected["browser"] = group_results.VERSIONS[engine]
        expected |= group_results.facts(fixture, row.get("delivery" if group in "AB" else "terminal"))
    else:
        require(
            row["failure"] in (*steps, "unverified")
            and ("line" not in row or type(row["line"]) is int and 0 < row["line"] < 500),
            "Unapproved failure label or line",
        )
        expected |= {k: row[k] for k in ("browser", "failure", "line") if k in row}
        if group != "A":
            require(
                row["reason"] in ("assertion", "timeout", "exception", "fixture-or-report"), "Unknown failure"
            )
            expected["reason"] = row["reason"]
    strict_equal(row, expected)


def validate(task, data):
    public = lab.reviewed()
    require(task in lab.TASKS, "Wrong dataset")
    if task == "regenerate-check":
        probe = lab.driver(task)
        probe.verify(data)
        for row in data["cases"]:
            require(
                row.get("browser", group_results.VERSIONS["chromium"]) == group_results.VERSIONS["chromium"]
                and (not row["passed"] or "browser" in row),
                "Different Chromium",
            )
        return
    lab.scripts()
    baseline = task == "completion"
    header = dict(**a_header(public), served=lab.WEB["A"]) if baseline else lab.common(public)
    attempts = data["attempts"]
    strict_equal({k: v for k, v in data.items() if k != "attempts"}, header)
    selected = set(A_PROFILES if baseline else lab.groups.PROFILES)
    require("suite" in attempts, "Missing initial suite")
    for idx in range(len(attempts)):
        attempt = attempts["suite" if not idx else ("retry-" if baseline else "retry") + str(idx)]
        if baseline:
            rows = {"A-" + r["engine"] + "-" + r["view"]: r for r in attempt}
            require(len(rows) == len(attempt), "Duplicate A profile")
        else:
            rows = attempt
        require(selected and rows.keys() == selected, "Wrong retry or incomplete initial suite")
        for key, row in rows.items():
            verify_entry(key, row)
        selected = {k for k, r in rows.items() if not r["passed"]}


def private_folder(folder):
    path = folder.absolute()
    require(
        path.resolve() == path
        and path.is_dir()
        and not path.is_relative_to(ROOT)
        and not path.stat().st_mode & 0o077,
        "Use a private directory outside the repository",
    )
    return path


def a_attempt(paths, common, proof, selected):
    require(selected and paths, "Unexpected retry")
    rows = []
    expected = selected.copy()
    for path in paths:
        record = path / "results.json"
        require(record.resolve() == record, "Linked browser result")
        profiles = checked(record)["profiles"]
        keys = {(r["engine"], r["view"]) for r in profiles}
        require(keys and keys <= expected, "Unrequested A profile")
        actual = a_results.read(path, common, proof, lab.WEB["A"], keys)
        for r in actual:
            engine, view = r["engine"], r["view"]
            lines = (path / f"{engine}-{view}.log").read_text().splitlines()
            reports = [json.loads(line) for line in lines if line.startswith("{") and line.endswith("}")]
            if reports:
                steps = group_results.field_checks("B", view)
                checks = reports[0].get("checks", [])
                require(
                    not reports[0].get("serviceChecks")
                    and len(checks) <= len(steps)
                    and all(all(row.get(k) == v for k, v in step.items()) for row, step in zip(checks, steps))
                    and (not r["passed"] or (len(checks) == len(steps) and "boundary" not in reports[0])),
                    "Unverified A viewport or observation",
                )
        rows.extend(actual)
        expected -= keys
    require(not expected, "Incomplete retry")
    return rows


def capture(task, matrix, first, retries):
    lab.scripts()
    _, common = lab.bind(matrix.resolve(strict=True))
    first = private_folder(first)
    if task == "regenerate-check":
        require(not retries, "Each regeneration replay is independent")
        path = first / "regenerate-check.json"
        require(path == path.resolve(), "Linked plan result")
        data = checked(path)
    elif task == "completion-groups":
        require(all(len(items) == 1 for items in retries), "Keep B/C/D retries together")
        data = group_results.combine(common, first, [private_folder(items[0]) for items in retries])
    else:
        public = lab.reviewed()
        header = a_header(public)
        attempts = {}
        selected = set(product(lab.paired.ENGINES, lab.groups.VIEWS))
        for i, paths in enumerate([[first], *retries]):
            rows = a_attempt([private_folder(p) for p in paths], header, public["groups"]["A"], selected)
            attempts["suite" if not i else f"retry-{i}"] = rows
            selected = {(r["engine"], r["view"]) for r in rows if not r["passed"]}
        data = dict(**header, served=lab.WEB["A"], attempts=attempts)
    validate(task, data)
    return data


def verify_timeline(data, checksums):
    """Output bytes are deterministic. Keep private observation times distinct from verdicts."""
    previous = 0
    expected = []
    for number, attempt in enumerate(data["attempts"], 1):
        began, ended = attempt["stagedAtNs"], attempt["recordedAtNs"]
        require(
            type(began) is int and type(ended) is int and previous < began < ended, "Invalid plan chronology"
        )
        previous = ended
        expected.append(
            dict(order=number, receipt=checksums[number - 1], stagedAtNs=began, recordedAtNs=ended)
        )
    require(len(checksums) == len(expected) == 2, "Two independent trials expected")
    strict_equal(data, dict(matrix=lab.MATRIX, batch=lab.BATCH, attempts=expected))


def timeline(matrix, first, second):
    lab.bind(matrix.resolve(strict=True))
    attempts = []
    for idx, location in enumerate((first, second), 1):
        folder = private_folder(location)
        prepared = folder / "A-prepare.log"
        report = folder / "regenerate-check.json"
        require(
            all(path.resolve() == path and path.is_file() for path in (prepared, report)),
            "Missing independent trial",
        )
        validate("regenerate-check", checked(report))
        attempts.append(
            dict(
                order=idx,
                receipt=digest(report),
                stagedAtNs=prepared.stat().st_mtime_ns,
                recordedAtNs=report.stat().st_mtime_ns,
            )
        )
    data = dict(matrix=lab.MATRIX, batch=lab.BATCH, attempts=attempts)
    verify_timeline(data, [row["receipt"] for row in attempts])
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="mode", required=True)
    process = sub.add_parser("capture")
    process.add_argument("task", choices=lab.TASKS)
    for name in ("matrix", "first", "output"):
        process.add_argument(name, type=Path)
    process.add_argument("--retry", type=Path, action="append", nargs="+", default=[])
    times = sub.add_parser("timeline")
    for name in ("matrix", "first", "second", "output"):
        times.add_argument(name, type=Path)
    verify = sub.add_parser("verify")
    verify.add_argument("task", choices=lab.TASKS)
    verify.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.mode in ("capture", "timeline"):
        data = (
            capture(args.task, args.matrix, args.first, args.retry)
            if args.mode == "capture"
            else timeline(args.matrix, args.first, args.second)
        )
        path = args.output.absolute()
        private_folder(path.parent)
        with path.open("x") as stream:
            print(json.dumps(data, indent=2, sort_keys=True), file=stream)
    else:
        path = args.input.absolute()
        require(path.resolve() == path, "Linked public input")
        validate(args.task, checked(path))
    print(getattr(args, "task", "timeline"), digest(path))


if __name__ == "__main__":
    main()
