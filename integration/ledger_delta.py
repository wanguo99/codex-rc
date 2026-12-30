"""Rebuild a frozen comparison and retain changed upstream evidence under stable main IDs."""

import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import FE, ROOT, read_pins, require
from coverage_index import build, jsonlines, table
from scripts.build.common import digest

BASE = ROOT / "docs/comparison/001"
FILES = ("features.tsv", "interactions.tsv", "operations.tsv", "websocket.tsv")


def compare(old, new):
    """Reject a delta whenever the row identity, scope, order, or definition changed."""
    require(old and new and old[0] == new[0] and len(new) == len(old), "Rebuild full comparison")
    header = old[0]
    require(header[0] in {"W", "F"} and header[-2] == "来源提交", "Expected evidence columns")
    ids = set()
    for left, right in zip(old[1:], new[1:]):
        require(
            len(left) == len(right) == len(header) and left[:-3] == right[:-3] and left[0] not in ids,
            "Check definitions and ID order",
        )
        ids.add(left[0])
        if left != right:
            yield [left[0], left[1], *left[-3:], *right[-3:]]


def remaining(changes, evidence):
    results = []
    for key, name, before, _, _, after, sha, location in changes:
        if before == after:
            continue
        source, _, n = location.partition(":")
        require(
            source == "frontend-fe13-results.jsonl" and n.isdecimal() and 0 < int(n) <= len(evidence),
            "Review upstream evidence format",
        )
        row = evidence[int(n) - 1]
        require(
            (key, after, sha) == (row["id"], row["status"], row["commit"])
            and row["kind"] == "direct"
            and row["remaining"].strip(),
            "Different upstream observation",
        )
        results.append([key, name, before, after, row["group"], location, row["remaining"]])
    return results


def rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle, delimiter="\t"))


def run(pins, output):
    previous = json.loads((BASE / "counts.json").read_text())
    require(previous["pins"] == read_pins(ROOT / "integration/batches/001.json"), "Check baseline")
    require(previous["pins"]["main"] == pins["main"], "Rebuild after any main change")
    with TemporaryDirectory() as scratch:
        current = Path(scratch) / "comparison"
        summary = build(pins, current)
        for name in FILES[2:]:
            require(digest(BASE / name) == digest(current / name), "Changed protocol")
        changes = {p: list(compare(rows(BASE / p), rows(current / p))) for p in FILES[:2]}
        details = remaining(
            changes["interactions.tsv"],
            list(jsonlines(pins[FE], "docs/progress/frontend-fe13-results.jsonl")),
        )
        output.mkdir()
        table(
            output / "changes.tsv",
            "编号 名称 原状态 原提交 原证据 新状态 新提交 新证据",
            changes["features.tsv"] + changes["interactions.tsv"],
        )
        table(output / "remaining.tsv", "交互 名称 原状态 新状态 组别 前端证据 分支列出的限制", details)
        summary.update(
            changes={k: len(v) for k, v in changes.items()},
            changedInteractionStatus=len(details),
            baseline=previous["pins"],
            tables={name: digest(current / name) for name in FILES},
        )
        (output / "counts.json").write_text(
            json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        )
        print(summary["changes"], len(details))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    run(read_pins(opts.pins), opts.output)
