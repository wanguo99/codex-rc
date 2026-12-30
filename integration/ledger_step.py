"""Compare an incremental upstream ledger with the frozen full candidate."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import BE, FE, ROOT, read_pins, require
from coverage_index import build, jsonlines, table
from frontend_increment import reviewed
import ledger_delta as ledger
from scripts.build.common import digest


def diff(left, right):
    require(
        all(left[k] == right[k] for k in ("features.tsv", "operations.tsv", "websocket.tsv")),
        "Not a Web-only ledger update",
    )
    return list(ledger.compare(left["interactions.tsv"], right["interactions.tsv"]))


def inputs(number, path):
    folder = ROOT / f"docs/comparison/{number}/ledger"
    receipt = json.loads((folder / "counts.json").read_bytes())
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    require(receipt["pins"] == pins, "Wrong ledger commits")
    result = build(pins, path)
    hashes = {name: digest(path / name) for name in ledger.FILES}
    require(
        hashes == receipt["tables"] and all(k in receipt and receipt[k] == v for k, v in result.items()),
        "Ledger inputs changed",
    )
    return pins, {name: ledger.rows(path / name) for name in ledger.FILES}


def run(number, out):
    pins, matrix = reviewed(number)
    with TemporaryDirectory() as space:
        base, before = inputs("010", Path(space) / "base")
        actual, after = inputs(number, Path(space) / "current")
    require(
        actual == pins
        and all(pins[k] == base[k] for k in (BE, "main"))
        and pins[FE] != base[FE]
        and set(matrix["groups"]) == set("BD"),
        "Wrong comparison",
    )
    changed = diff(before, after)
    reasons = ledger.remaining(
        changed, list(jsonlines(pins[FE], "docs/progress/frontend-fe13-results.jsonl"))
    )
    by_id = {k[0]: k for k in reasons}
    data = []
    for row in changed:
        reason = by_id.get(row[0])
        data.append(row + ([reason[4], reason[-1]] if reason else ["", ""]))
    table(
        out, f"W 名称 010状态 010来源 010证据 {number}状态 {number}来源 {number}证据 改判组别 改判限制", data
    )
    print(number, len(data), len(reasons))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("number")
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    run(args.number, args.output)
