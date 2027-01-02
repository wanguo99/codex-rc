"""Reconcile all 010 first failures with independently retained retests, by suite and line."""

import argparse
from collections import Counter
import json
from pathlib import Path

from batch import ROOT, read_pins, require
from browser_matrix import setup, verdict
from candidate_series import CANDIDATES
from coverage_index import table
import joint
import joint_repeat as replay
from rollup import identity
from scripts.build.common import digest

NUMBER = "010"
TOOL = "bfd9bc5f5c48c4d73bf81713a31b77c341f654188fc37d7fe9b11b7628cc8dbd"
SUITES = "6950b18851b97f5551c2b5426f0a7e07591d726db2bfdca4e669a6961d3a8388"
PREVIOUS = {
    "blank": joint.Inputs("blank-immediate", "AB", ("webkit",)),
    "draft-loss": joint.Inputs("prompt-server", "AD", ("chromium",)),
}
FIELDS = "套件 组 场景 内核 视口 首轮行 首轮原因 首轮位置 复验文件 复验序号 复验结果 复验原因 复验位置"


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate field")
    return dict(pairs)


def parse(path, jsonl=False):
    require(path.resolve() == path and path.is_file(), "Missing or linked input")
    parts = path.read_bytes().splitlines() if jsonl else [path.read_bytes()]
    rows = [json.loads(b, object_pairs_hook=unique) for b in parts]
    return rows if jsonl else rows[0]


def verify(name, suite, matrix, first, prior, again, hashes):
    require(list(map(identity, first)) == sorted(suite.scope()), "Incomplete or reordered first attempts")
    expected = PREVIOUS[name].scope() if name in PREVIOUS else set()
    require(list(map(identity, prior)) == sorted(expected), "Different earlier repetition")
    missing = {identity(r) for r in first if not r["passed"]}
    jobs = replay.schedule(name, suite, missing, expected)
    rows = again["repeat"]
    require(
        list(map(identity, rows)) == [key for _, job in jobs for key in sorted(job.scope())],
        "Different repetition schedule",
    )
    versions = {}
    for row in first + prior + rows:
        verdict(row, matrix)
        if row.get("browser"):
            key = row["engine"]
            require(versions.setdefault(key, row["browser"]) == row["browser"], "Browser changed")
    report = dict(
        batch=matrix["batch"],
        suite=name,
        tool=TOOL,
        sources=hashes,
        repeat=rows,
        **replay.review(first, prior, rows),
    )
    # Direct equality would treat booleans as integer row numbers.
    require(json.dumps(report, sort_keys=True) == json.dumps(again, sort_keys=True), "Unmatched repetition")
    return report


def index_suite(book, name, suite, matrix):
    path = book / (name + ".jsonl")
    first = parse(path, True)
    hashes = {path.name: digest(path)}
    prior = []
    if name in replay.PREVIOUS:
        old = book / (replay.PREVIOUS[name][0] + ".jsonl")
        prior = parse(old, True)
        hashes[old.name] = digest(old)
    repeat = book / "retests" / (name + ".json")
    report = verify(name, suite, matrix, first, prior, parse(repeat), hashes)
    lookup = {"prior": prior, "repeat": report["repeat"]}
    files = {**hashes, "retests/" + repeat.name: digest(repeat)}
    lines = []
    totals = Counter()

    def count(key, event):
        totals[key[0], "clients" if key[1] == "clients" else "business", event] += 1

    for r in first:
        count(identity(r), "first")
        if not r["passed"]:
            count(identity(r), "failed")
    for item in report["compared"]:
        key = item["key"]
        before = first[item["first"] - 1]
        after = lookup[item["source"]][item["line"] - 1]
        source = old.name if item["source"] == "prior" else "retests/" + repeat.name + "#repeat"
        label = verdict(after, matrix)
        count(key, "replayed")
        if not after["passed"]:
            count(key, "repeatFailed")
        lines.append(
            [
                name,
                *key,
                str(item["first"]),
                before["reason"],
                before["failure"],
                source,
                str(item["line"]),
                label,
                after.get("reason", ""),
                after.get("failure", ""),
            ]
        )
    for extra in report["extra"]:
        count(extra["key"], "control")
        if not extra["passed"]:
            count(extra["key"], "controlFailed")
    return files, lines, totals


def evaluate(book=replay.BOOK):
    matrix, files = setup(book, read_pins(ROOT / f"integration/batches/{NUMBER}.json"))
    require(
        (matrix["batch"], files["matrix.json"]) == CANDIDATES[NUMBER]
        and digest(Path(replay.__file__)) == TOOL
        and digest(Path(joint.__file__)) == SUITES,
        "Review different inputs or tools",
    )
    require(
        {f.name for f in (book / "retests").iterdir()} == {n + ".json" for n in joint.SUITES},
        "Need exactly the 43 suite reports",
    )
    totals = Counter()
    lines = []
    for name, suite in joint.SUITES.items():
        sources, rows, counts = index_suite(book, name, suite, matrix)
        require(not files.keys() & sources.keys(), "File used twice")
        files.update(sources)
        lines.extend(rows)
        totals.update(counts)

    def section(group, kind):
        values = {
            k: totals[group, kind, k]
            for k in ("first", "failed", "replayed", "repeatFailed", "control", "controlFailed")
        }
        require(values["failed"] == values["replayed"], "Unverified failures")
        return values

    groups = {g: {k: section(g, k) for k in ("business", "clients")} for g in "ABCD"}
    require(
        len(joint.SUITES) == 43
        and sum(v["first"] for row in groups.values() for v in row.values()) == 4250
        and sum(group["business"]["first"] for group in groups.values()) == 3674
        and len(lines) == sum(v["failed"] for row in groups.values() for v in row.values())
        and len({tuple(row[:6]) for row in lines}) == len(lines),
        "Changed first population",
    )
    return dict(batch=matrix["batch"], suites=len(joint.SUITES), inputs=files, groups=groups), lines


def publish(folder):
    summary, lines = evaluate()
    folder.mkdir()
    table(folder / "failed.tsv", FIELDS, lines)
    summary["failedTable"] = digest(folder / "failed.tsv")
    with (folder / "summary.json").open("x") as f:
        print(json.dumps(summary, sort_keys=True, indent=2), file=f)
    print(len(lines), summary["groups"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    publish(parser.parse_args().output)
