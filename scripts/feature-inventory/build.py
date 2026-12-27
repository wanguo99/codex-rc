"""Build or verify the local, deterministic feature inventory without changing the product."""

import argparse
import gzip
import json
import os
from pathlib import Path
import tempfile

from common import DOC, WORK, read, require
from comparison import Comparison
from comparison_reports import artifacts as comparison_artifacts
from evidence import collect, RESULT
from report_data import Report
from reports import coverage, crosscheck, gaps, overview
from scan import ensure_scan
from tables import csv_bytes, datasets
from upgrade import Upgrade
from web_page import render


def artifacts(report):
    yield from report.upgrade.artifacts()
    yield from comparison_artifacts(report)
    for filename, (header, entries) in datasets(report).items():
        yield filename, csv_bytes(header, entries, filename.endswith(".gz"))
    for filename, fn in [
        ("coverage.md", coverage),
        ("crosscheck.md", crosscheck),
        ("gaps.md", gaps),
        ("README.md", overview),
        ("index.html", render),
    ]:
        yield filename, (fn(report).rstrip() + "\n").encode()
    yield "stats.json", (json.dumps(report.stats, ensure_ascii=False, indent=2) + "\n").encode()


def build(check=False, rescan=False, expand=False, verify_logs=False):
    ensure_scan(force=rescan)
    if verify_logs:
        require(collect() == json.loads(read(RESULT)), "本地原始运行与封存摘要不同，需手动复核")
    report = Report()
    report.comparison = Comparison(report.rows)
    report.comparison.verify()
    report.upgrade = Upgrade(report)
    report.stats["upgrade"] = report.upgrade.stats
    summary = report.stats
    changed = []
    expected = set()
    # Validate the entire batch before replacing any prior generated document.
    with tempfile.TemporaryDirectory(dir=WORK) as batch:
        for name, data in artifacts(report):
            require(name not in expected, name)
            expected.add(name)
            destination = DOC / name
            if not destination.is_file() or destination.read_bytes() != data:
                changed.append(name)
                if not check:
                    (Path(batch) / name).parent.mkdir(parents=True, exist_ok=True)
                    (Path(batch) / name).write_bytes(data)
            if expand and name == "code-units.csv.gz":
                full = WORK / "code-units.csv"
                full.write_bytes(gzip.decompress(data))
                print("Ledger", full.relative_to(WORK.parent.parent))
        if check:
            require(not changed, "报告缺失或过期，请运行 build.py 后复核 " + ", ".join(changed))
        else:
            for name in changed:
                (DOC / name).parent.mkdir(parents=True, exist_ok=True)
                os.replace(Path(batch) / name, DOC / name)
    print(f"{len(expected)} outputs verified, {len(changed)} updated")
    print("Inventory", summary["features"], summary["status"])
    print("Ledger", summary["totalUnits"], "units,", summary["unclassified"], "unclassified")
    print("Evidence", summary["test"])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare all generated content byte for byte without writing to docs.",
    )
    parser.add_argument(
        "--rescan",
        action="store_true",
        help="Regenerate both pinned indexes using the existing frontend parser dependencies.",
    )
    parser.add_argument(
        "--expand",
        action="store_true",
        help="Also write .local/feature-inventory/code-units.csv for direct spreadsheet use.",
    )
    parser.add_argument(
        "--verify-logs",
        action="store_true",
        help="Only on the evidence host. Require the matching original private logs.",
    )
    build(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
