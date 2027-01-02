"""Recompute HTTP observations and paired WSS transcripts from isolated 018 attempts."""

import argparse
import json
from pathlib import Path

from batch import ROOT, require
from channel_results import CASES, fresh_copies, transcript
from evidence import checked_group, context
from scripts.build.common import digest
import service_018 as service
from service_018_extended import catalog, SEPARATE
from service_results import attempt, summarize
from verify_matrix import checked


def inspect(folder, expected, ids, suites):
    record = checked(folder / "service.json")
    plan = checked(folder / "plan.json")
    require(all(plan[k] == v for k, v in expected.items()), "Unexpected candidate")
    names = plan["suites"]
    require(names and set(names) <= suites and len(set(names)) == len(names), "Unexpected suite")
    log = folder / "result.log"
    rows, facts = attempt(folder / "captures", log, plan["binary"], ids, names, service.INVENTORY)
    require(set(names) == rows.keys(), "Incomplete service input")
    result = summarize(ids, names, [("initial", rows, facts)])
    require(
        record == dict(plan, log=digest(log), exit=int(bool(result["initialFailures"])), results=result),
        "Service evidence mismatch",
    )
    more = {}
    if (folder / "completion.json").exists():
        more = checked(folder / "completion.json")
        require(
            more["order"] == list(rows)
            and more["driver"] == digest(ROOT / "integration/service_018_extended.py")
            and more["jobs"] in range(1, 5),
            "Completion order changed",
        )
    else:
        require(list(rows) == names, "Unbound completion order")
    return rows, facts, dict(source=digest(folder / "service.json"), log=record["log"], **more)


def combine(matrix, pair, initial, repeat):
    pins, ids = service.reviewed(service.SUITES)
    current = context(matrix, pins)
    _, proof = checked_group(matrix, current, pair)
    public = ROOT / "docs/acceptance/018"
    saved = checked(public / f"service-{pair}.json")
    require(
        proof == checked(public / "matrix.json")["groups"][pair]
        and saved["binary"] == proof["binarySha256"]
        and saved["run"] == proof["run"]
        and saved["batch"] == current[0]["batch"]
        and saved["pins"] == pins
        and saved["pair"] == pair,
        "Unexpected candidate",
    )
    expected = {
        k: saved[k]
        for k in (
            "batch",
            "run",
            "pair",
            "binary",
            "web",
            "tool",
            "inventory",
            "matrixSource",
            "pins",
            "runner",
        )
    }
    require(digest(initial[0] / "service.json") == digest(public / f"service-{pair}.json"), "Wrong first run")
    suites = set(service.SUITES) | set(catalog()) | SEPARATE
    require(len(suites) == 237 and CASES.keys() <= suites, "Review changed coverage")
    fresh_copies(matrix, initial + repeat)
    audit = []
    inputs = []
    channels = {k: [] for k in sorted(CASES)}
    for mode, folders in [("initial", initial), ("repeat", repeat)]:
        for folder in folders:
            rows, facts, info = inspect(folder, expected, ids, suites)
            audit.append(dict(mode=mode, **info))
            inputs.append((mode, rows, facts))
            for name in sorted(CASES.keys() & rows.keys()):
                channels[name].append(
                    dict(mode=mode, **transcript(name, folder / "captures" / (name + ".log"), rows[name]))
                )
    first = summarize(ids, suites, inputs[: len(initial)])
    result = summarize(ids, suites, inputs)
    require(all(channels.values()), "Missing WSS transcripts")
    return dict(**expected, sources=audit, firstCoverage=first["coverage"], channels=channels, results=result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("pair", choices=("C", "D"))
    cli.add_argument("destination", type=Path)
    cli.add_argument("--initial", type=Path, nargs="+", required=True)
    cli.add_argument("--repeat", type=Path, nargs="+", default=[])
    args = cli.parse_args()
    output = combine(args.matrix, args.pair, args.initial, args.repeat)
    with args.destination.open("x") as stream:
        print(json.dumps(output, sort_keys=True, separators=(",", ":")), file=stream)
    print(args.pair, output["results"]["remainingFailures"])
