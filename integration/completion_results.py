"""Bind A completion probes to exact served files. Keep pilot, suite and repeat results separate."""

import argparse
from itertools import product
import json
from pathlib import Path

from batch import ROOT, read_pins
import completion
from evidence import checked_group, context
from observations import inputs_for
from paired import ENGINES
from rollup import tls_files
from scripts.build.common import digest, require

VIEWS = ("desktop", "touch")


def verify(entry, raw, proof, served):
    engine, view = entry["engine"], entry["view"]
    require(
        engine in ENGINES and view in VIEWS and type(entry["exit"]) is int and 0 <= entry["exit"] <= 255,
        "Invalid completion input",
    )
    reports = [json.loads(l) for l in raw.splitlines() if l.startswith("{") and l.endswith("}")]
    require(len(reports) <= 1, "Repeated browser report")
    clean = completion.receipts(raw, entry["exit"], engine, proof["frontendFiles"])
    require(
        entry == dict(engine=engine, view=view, log=entry["log"], **clean),
        "Completion result differs",
    )
    if reports:
        require(all(reports[0].get(k) == v for k, v in served.items()), "Different HTTPS assets")
    require(reports or not clean["passed"], "No receipt")
    return (engine, view)


def read(directory, common, proof, served, selected):
    root = directory.absolute()
    require(root == root.resolve() and not root.is_relative_to(ROOT), "Use private logs")
    data = json.loads((root / "results.json").read_bytes())
    entries = data.pop("profiles")
    require(data == common and bool(entries), "Different completion batch or tool")
    seen = set()
    for e in entries:
        key = (e["engine"], e["view"])
        require(key in selected and key not in seen, "Unexpected browser profile")
        file = root / ("-".join(key) + ".log")
        require(file.resolve() == file and digest(file) == e["log"], "Changed browser log")
        seen.add(verify(e, file.read_text(), proof, served))
    require(seen == selected, "Missing A profiles")
    return entries


def run(a):
    pins = read_pins(ROOT / f"integration/batches/{a.number}.json")
    published, _ = inputs_for(ROOT / "docs/acceptance" / a.number, pins)
    matrix = a.matrix.resolve(strict=True)
    source = context(matrix, pins)
    path, proof = checked_group(matrix, source, "A")
    require(
        proof == published["groups"]["A"]
        and source[0]["batch"] == published["batch"]
        and source[1] == published["sources"],
        "Different A source",
    )
    served = tls_files(path / "frontend/dist")
    common = dict(
        number=a.number,
        group="A",
        batch=published["batch"],
        pins=pins,
        tools=completion.tools(),
        scope="python-source",
        run=proof["run"],
        web=proof["frontendSha256"],
    )
    attempts = {}
    if a.pilot:
        attempts["pilot"] = read(a.pilot, common, proof, served, {("chromium", "desktop")})
    attempts["suite"] = read(a.suite, common, proof, served, set(product(ENGINES, VIEWS)))
    last = attempts["suite"]
    for i, retry in enumerate(a.retry, 1):
        failed = {(r["engine"], r["view"]) for r in last if not r["passed"]}
        last = read(retry, common, proof, served, failed)
        attempts["retry-" + str(i)] = last
    report = dict(**common, served=served, attempts=attempts)
    with a.output.open("x") as out:
        print(json.dumps(report, indent=2, sort_keys=True), file=out)
    print(a.number, {k: [sum(v["passed"] for v in rows), len(rows)] for k, rows in attempts.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", choices=("001", "007"))
    for k in ("matrix", "suite", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--pilot", type=Path)
    p.add_argument("--retry", type=Path, action="append", default=[])
    run(p.parse_args())
