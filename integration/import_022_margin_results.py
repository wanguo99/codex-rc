"""Validate 022 supplementary observations against first runs and the exact 022 D artifacts."""

import argparse
import json
from pathlib import Path

from batch import require
from candidate_controls import bound
from evidence import checked_group, context
import import_022 as probe
import import_022_margin as cases
import import_022_results as report
from scripts.build.common import digest


def observations(log):
    require("IMPORT " not in log and "MARGIN " in log, "Missing or mixed observations")
    result = []
    fields = dict(manual=5, before=5, after=5, recovered=3, missing=3, changed=5, noTransfer=2)
    for line in log.splitlines():
        if not line.startswith("MARGIN "):
            continue
        _, name, *args = line.split()
        require(
            fields.get(name) == len(args) and all(len(v) == 1 and v in "01234" for v in args),
            "Unexpected margin evidence",
        )
        result.append([name, *map(int, args)])
    return result


def sequence(events, case, mode, failure):
    require(case == mode, "Wrong diagnostic input")
    steps = [e[0] for e in events]
    if case == "temporary_check":
        require(failure in (None, "checkpoint"), "Review restart failure")
        report.exact(steps, ["manual", "before", "after", "recovered"])
    else:
        require(case == "changed_account" and failure in ("revalidate", "transfer"), "Review account result")
        report.exact(steps, ["missing", "changed"] + (["noTransfer"] if failure == "revalidate" else []))


def archive(matrix, root):
    pins, _ = probe.reviewed(probe.original.IDENTITY)
    src = context(matrix, pins)
    require(src[0]["batch"] == probe.BATCH, "Wrong batch")
    target, proof = checked_group(matrix, src, "D")
    selectors = {key: (key, cases, fn, key) for key, fn in cases.INPUTS.items()}
    rust = bound(report.rust, CONTRASTS=selectors, observations=observations, verify_sequence=sequence)
    read = bound(report.read, CONTRASTS=selectors, rust=rust)
    rows = []
    seen = set()
    for case, (first, prior) in cases.source_rows().items():
        row = read(root / case, "D", case, proof, target, pins, case)
        for source in (first, prior):
            for field in ("binary", "web", "run", "case", "group", "selector"):
                report.exact(row[field], source[field])
            seen.add(source["attempt"])
        seen.add(row["attempt"])
        rows.append(dict(row, first=first["attempt"], diagnosticPrior=prior["attempt"]))
    require(len(seen) == 6, "Duplicate attempt")
    return dict(
        batch=probe.BATCH,
        pins=pins,
        prior=digest(cases.OUTPUT),
        entry=digest(Path(cases.__file__)),
        contract=probe.original.CURRENT,
        originalFixture=probe.VERIFY,
        rows=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "root", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    record = archive(args.matrix.absolute(), args.root.absolute())
    with args.output.open("x") as output:
        print(json.dumps(record, indent=2), file=output)
    raise SystemExit(int(any(r["exit"] for r in record["rows"])))
