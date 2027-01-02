"""Audit a pinned FE13 browser history lab and publish only safe counts and source references."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, read_pins, require
from coverage_index import table
from history_lab import LEDGER, entries, input_data, plan
from observations import DEFINITIONS, NUMBERS, definitions, field, inputs_for
from paired import ENGINES
from scripts.build.common import digest

LANES = ("first", "repeat", "units")
SCOPES = (*ENGINES, "node")
TOTALS = ("tests", "pass", "fail", "skipped", "cancelled", "todo")
SHA = re.compile("[0-9a-f]{64}")
LOCATION = re.compile(
    r"(?:docs/web-feature-inventory/tests|scripts/frontend_acceptance|frontend/(?:src|tests))"
    r"/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.(?:mjs|js|ts|vue):[1-9]\d*(?::[1-9]\d*)?"
)


def active_interactions(number, pins, binding):
    """Use only the active W identifiers, never another batch's test results."""
    require(number in NUMBERS, "Review browser history batch")
    matrix, mapping = inputs_for(ROOT / "docs/acceptance" / number, pins)
    require(matrix["batch"] == NUMBERS[number], "Mismatched history number")
    require((mapping is None) == (number == "001"), "Wrong history inventory reference")
    group = binding["group"]
    require(group in ("A", "B"), "Expected a Python browser group")
    proof = matrix["groups"][group]
    require(
        binding
        == dict(
            commit=pins[FE],
            main=pins["main"],
            batch=matrix["batch"],
            group=group,
            web=matrix["sources"]["frontend" if group == "A" else "rust-frontend"]["tree"],
            python=matrix["sources"]["backend"]["tree"],
            run=proof["run"],
            sha256=proof["frontendSha256"],
        ),
        "History lab differs from the published build",
    )
    if mapping:
        mapping = {**mapping, "fields": ["W", "替换终点"], "sha256": DEFINITIONS["interactions.tsv"]}
    index = ROOT / "docs/comparison" / (mapping["number"] if mapping else number)
    _, interactions, _ = definitions(index, include_units=mapping is None)
    return {r["W"] for r in interactions if not field(r["替换终点"])}, mapping


def read_selection(lab, binding, through, partial):
    batches = entries(lab, binding)
    records = {}
    parents = {}
    for engine in ENGINES:
        first = {}
        for lane in LANES[: LANES.index(through) + 1]:
            path = lab / ".local" / f"record-{engine}-{lane}" / "attempts.jsonl"
            if partial and not path.exists():
                continue
            requested = (
                list(range(1, len(batches) + 1))
                if lane == "first"
                else [n for n, x in first.items() if x["status"]]
            )
            if not requested:
                require(not path.exists(), "No red selection to replay")
                continue
            expected = plan(batches, requested, lane)
            observed = list(map(json.loads, path.read_bytes().splitlines()))
            if partial:
                expected = expected[: len(observed)]
            require(len(observed) == len(expected), "Incomplete Web attempts")
            for (part, files), rec in zip(expected, observed, strict=True):
                name = rec["run"]
                require(
                    re.fullmatch(r"fe-history-[a-z0-9_-]{6,24}", name)
                    and name not in records
                    and rec["part"] == part
                    and rec["engine"] == engine
                    and rec["files"] == len(files),
                    "Unexpected Web selection",
                )
                raw = lab / ".local" / name / "run.json"
                meta = json.loads(raw.read_bytes())
                require(
                    rec["receipt"] == digest(raw)
                    and meta["suite"] == "history"
                    and meta["assets"] == binding["sha256"]
                    and rec["status"] == meta["exitCode"]
                    and rec["seconds"] == meta["seconds"]
                    and rec["status"] in (0, 1)
                    and meta["engine"] == engine
                    and not meta["owner"]
                    and not meta["priority"]
                    and meta["cases"]
                    and meta["probes"]
                    and meta["jobs"] == 1
                    and meta["match"] == ",".join(files)
                    and sorted(Path(k).name for k in meta["files"]) == sorted(files),
                    "Different Web input",
                )
                if lane == "first":
                    first[part] = rec
                else:
                    parent = first[int(str(part).split("-")[0])]
                    require(parent["status"] == 1, "Only repeat failed selections")
                    parents[name] = parent["run"]
                records[name] = rec | dict(lane=lane, number=len(records) + 1)
    require(records, "No browser evidence")
    if not partial:
        local = lab / ".local"
        require(
            {f.name for f in local.glob("fe-history-*")} == records.keys()
            and {f.name for f in local.glob("record-*")}
            == {f"record-{r['engine']}-{r['lane']}" for r in records.values()},
            "Unexpected or omitted Web attempts",
        )
    return records, parents


def audit(checkout, lab, records, parents):
    # FE13 checks the source and actual assertion logs in each selected run.
    with TemporaryDirectory(dir=checkout / ".local") as name:
        tmp = Path(name)
        out = tmp / "report"
        manifest = tmp / "selected"
        manifest.write_text("".join(r + "\n" for r in records))
        cmd = [
            sys.executable,
            "-B",
            "scripts/frontend_acceptance/fe13_coverage.py",
            "--lab",
            lab,
            "--out",
            out,
            "--manifest",
            manifest,
            "--compact",
        ]
        for child, parent in parents.items():
            if records[child]["lane"] == "repeat":
                cmd.extend(["--replay", parent, child])
        subprocess.run(
            cmd,
            cwd=checkout,
            env=dict(
                PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=name, TMPDIR=name, PYTHONDONTWRITEBYTECODE="1"
            ),
            check=True,
            stdout=subprocess.DEVNULL,
        )
        report = json.loads((out / "summary.json").read_bytes())
        require(set(report["runs"]) == set(records), "Browser evidence missing")
        data = {}
        for scope in SCOPES:
            file = out / (scope + ".jsonl")
            require(report["sha256"][scope] == digest(file), "Changed coverage")
            data[scope] = list(map(json.loads, file.read_bytes().splitlines()))
        return report, data


def exception(row):
    require(
        str(row["no"]).isdigit()
        and str(row["outputLine"]).isdigit()
        and row["status"] in ("fail", "skip", "skipped"),
        "Unexpected TAP status",
    )
    result = dict(no=int(row["no"]), line=int(row["outputLine"]), status=row["status"])
    for key in ("source", "registration", "stop"):
        value = row.get(key)
        if value and LOCATION.fullmatch(value):
            result[key] = value
    return result


def receipt(meta, record, parent):
    require(
        meta["state"] in ("complete", "failed", "skipped")
        and meta["filtered"]
        and meta["suite"] == "history"
        and meta["sha256"] == record["receipt"]
        and meta["engine"] == record["engine"]
        and meta["exitCode"] == record["status"]
        and meta["seconds"] == record["seconds"]
        and (meta["state"] == "failed") == (meta["exitCode"] == 1)
        and not meta.get("diagnostic")
        and (meta["state"] == "complete" or not meta["eligible"])
        and type(meta["eligible"]) is bool
        and set(meta["observedLines"]) <= set(SCOPES)
        and all(SHA.fullmatch(meta[k]) for k in ("inputSha256", "sha256", "titlesSha256")),
        "Wrong or incomplete FE13 run",
    )
    totals = {k: meta["totals"][k] for k in TOTALS}
    problems = list(map(exception, meta["exceptions"]))
    require(
        all(type(n) is int and n >= 0 for n in totals.values())
        and totals["tests"] > 0
        and sum(totals[k] for k in TOTALS[1:]) == totals["tests"]
        and len(problems) == totals["tests"] - totals["pass"]
        and sum(v["status"] == "fail" for v in problems) == totals["fail"]
        and (not problems or not meta["eligible"]),
        "Unexpected TAP totals",
    )
    return (
        {k: record[k] for k in ("number", "engine", "lane", "part", "files", "seconds")}
        | {
            k: meta[k]
            for k in ("state", "eligible", "sha256", "titlesSha256", "inputSha256", "observedLines")
        }
        | dict(totals=totals, exceptions=problems, parent=parent)
    )


def pointers(row, records, runs, scope):
    valid, excluded, routes, direct = set(), set(), set(), set()
    selected = set(row.get("direct", []))
    require(selected <= row.get("hits", {}).keys(), "Missing direct observation")
    for kind, numbers in (("hits", valid), ("ineligibleHits", excluded)):
        for key, hits in row.get(kind, {}).items():
            for name, _ in hits:
                meta = runs[name]
                require(
                    meta["eligible"] == (kind == "hits")
                    and scope in meta["observedLines"]
                    and (scope == "node" or meta["engine"] == scope),
                    "Ineligible or different engine",
                )
                numbers.add(records[name]["number"])
                if kind == "hits" and key in selected:
                    direct.add(records[name]["number"])
    for names in row.get("transportOnly", {}).values():
        for name in names:
            require(runs[name]["engine"] == scope, "Different engine for transport")
            routes.add(records[name]["number"])
    level = "直接" if direct else "间接" if valid or excluded else "触发" if routes else "未测"
    require(level == row["level"] and (not selected or direct), "Unexpected observation level")
    category = "仅失败或跳过" if excluded and not valid else level
    return category, *[[str(v) for v in sorted(numbers)] for numbers in (direct, valid, excluded, routes)]


def publish(out, binding, records, parents, report, data, partial, through, active, *, mapping=None):
    src = report["source"]
    require(
        report["selected"]
        and binding["group"] == src["group"]
        and binding["commit"] == src["checkout"]
        and src["matrixSha256"] == LEDGER
        and src["tree"] == binding["web"]
        and src["backend"] == binding["main"]
        and src["backendTree"] == binding["python"],
        "Inconsistent source trees",
    )
    runs = report["runs"]
    require(
        runs.keys() == records.keys()
        and data.keys() == report["summary"].keys() == report["sha256"].keys() == set(SCOPES),
        "Incomplete browser history report",
    )
    items = []
    counts = {}
    for name, r in records.items():
        parent = parents.get(name)
        require(runs[name].get("replayOf") == (parent if r["lane"] == "repeat" else None), "Replay mismatch")
        rec = receipt(runs[name], r, records[parent]["number"] if parent else None)
        items.append(rec)
        summary = counts.setdefault(r["engine"], {}).setdefault(r["lane"], Counter())
        summary.update(rec["totals"])
        summary.update(runs=1, eligible=int(rec["eligible"]), files=r["files"])
    lines = []
    kinds = {}
    for scope, rows in data.items():
        require(len(rows) == len(active) and {r["id"] for r in rows} == active, "Missing interactions")
        require(Counter(r["level"] for r in rows) == Counter(report["summary"][scope]), "Inconsistent totals")
        kinds[scope] = Counter()
        for row in rows:
            cells = pointers(row, records, runs, scope)
            kinds[scope][cells[0]] += 1
            lines.append([row["id"], scope, *cells])
    require(
        not out.exists() and (not partial or not out.is_relative_to(ROOT)),
        "Use a new private path for a partial review",
    )
    out.mkdir(parents=True)
    with (out / "attempts.jsonl").open("x") as log:
        for rec in items:
            print(json.dumps(rec, separators=(",", ":")), file=log)
    table(out / "interactions.tsv", "W 环境 观察 直接组 有效组 失败或跳过组 仅接口组", lines)
    result = dict(
        binding=binding,
        partial=partial,
        through=through,
        matrixSha256=LEDGER,
        counts=counts,
        observations=kinds,
        privateDigests=report["sha256"],
        sha256={k: digest(out / k) for k in ("attempts.jsonl", "interactions.tsv")},
    )
    if mapping:
        result["mapping"] = mapping
    (out / "summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    print(binding["group"], len(items), json.dumps(kinds, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("pins", "matrix", "checkout", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("group", choices=("A", "B"))
    parser.add_argument("--through", choices=LANES, default="first")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    require(__debug__ and os.geteuid(), "Use an unprivileged interpreter")
    os.umask(0o077)
    checkout = args.checkout.resolve(strict=True)
    matrix = args.matrix.resolve(strict=True)
    pins = read_pins(args.pins)
    _, lab, binding = input_data(pins, matrix, checkout, args.group)
    active, mapping = active_interactions(args.pins.stem, pins, binding)
    records, parents = read_selection(lab, binding, args.through, args.partial)
    report, data = audit(checkout, lab, records, parents)
    _, _, again = input_data(pins, matrix, checkout, args.group)
    require(again == binding, "Source changed during audit")
    entries(lab, binding)
    publish(
        args.out.resolve(),
        binding,
        records,
        parents,
        report,
        data,
        args.partial,
        args.through,
        active,
        mapping=mapping,
    )


if __name__ == "__main__":
    main()
