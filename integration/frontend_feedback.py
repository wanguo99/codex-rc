"""Reconcile FE13.15 feedback with 001–013 records at the frozen public handoff."""

import argparse
from collections import Counter
import json
from pathlib import Path

from batch import ROOT, require
from frontend_feedback_runs import browser, paths
from frontend_feedback_sources import CUTOFF, ORIGINAL, batch, batches, checksum, sources
from frontend_feedback_special import supplements

TARGET = ROOT / "docs/acceptance/014/feedback.json"


def build():
    fixed, changed = batches()
    issues, frontend = sources(fixed)
    files = paths()
    cases = browser(issues, files)
    extra = supplements(issues, files)
    fids = {k for d in issues.values() for k in d["scope"]["reportedF"]}
    wids = {k for d in issues.values() for k in d["scope"]["reportedW"]}
    counts = Counter(d["priority"] for d in issues.values())
    shared = {i for v in issues.values() for i in v["frontend"]["sharedResultLines"]}
    empty = [v["id"] for v in issues.values() if not v["frontend"]["sharedResultLines"]]
    require(
        (len(fids), len(wids), counts) == (50, 55, {"P0": 2, "P1": 3, "P2": 21}), "Unexpected handoff scope"
    )
    return dict(
        handoff=batch("014"),
        original=ORIGINAL,
        cutoff=CUTOFF,
        changesSince013=changed,
        scope=dict(
            issues=len(issues),
            reportedF=len(fids),
            reportedW=len(wids),
            priority=counts,
            sharedResultCount=len(shared),
            withoutSharedResult=empty,
        ),
        items={d["id"]: d for d in issues.values()},
        frontend=frontend,
        independentBatches=fixed,
        browser=cases,
        relatedFiles=extra,
    )


def render(report):
    return (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--check", type=Path, nargs="?", const=TARGET, help="compare a published file, default mode"
    )
    action.add_argument("--write", type=Path, help="create a new file")
    args = parser.parse_args()
    report = build()
    raw = render(report)
    if args.write:
        with args.write.open("xb") as fp:
            fp.write(raw)
    else:
        require((args.check or TARGET).read_bytes() == raw, "Feedback report mismatch")
    print(
        report["scope"]["issues"],
        "issues,",
        report["browser"]["scannedRows"],
        "browser records, SHA-256",
        checksum(raw),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
