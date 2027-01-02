"""Record one two-group incremental test without admitting it as full matrix evidence."""

import argparse
import json
from pathlib import Path
import shutil

from batch import read_pins
from evidence import checked_group, context
from scripts.build.common import require


def validate(records, runs):
    groups = sorted(records)
    require(groups in (list("AC"), list("BD"), list("AB"), list("CD")), "Need the affected pair")
    require(len(runs) == 2 and {row["run"] for row in records.values()} == runs, "Extra or reused runs")
    a, b = [records[k] for k in groups]
    require(a["binarySha256"] != b["binarySha256"], "Shared service")
    if groups in (list("AC"), list("BD")):
        for key in ("frontendSha256", "frontendFiles", "cacheKey"):
            require(a[key] == b[key], "Different Web in one pair")
        require({a["cacheHit"], b["cacheHit"]} == {False, True}, "Expected one Web build and one reuse")
    else:
        for key in ("frontendSha256", "cacheKey"):
            require(a[key] != b[key], "Web inputs were not independent")
        require(a["cacheHit"] is False and b["cacheHit"] is False, "Expected two Web builds")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("groups", choices=("AC", "BD", "AB", "CD"))
    args = p.parse_args()
    root = args.matrix.absolute()
    src = context(root, read_pins(args.pins))
    records = {k: checked_group(root, src, k)[1] for k in args.groups}
    validate(records, {i.name for i in (root / ".local/acceptance").iterdir()})
    version, selected, freeze = src
    report = dict(
        **freeze,
        framework=version["framework"],
        branches=version["branches"],
        sources=selected,
        groups=records,
        kind="incremental",
    )
    args.dest.mkdir(mode=0o700)
    shutil.copyfile(root / "versions.json", args.dest / "versions.json")
    shutil.copyfile(root / ".local/matrix/freeze.json", args.dest / "freeze.json")
    with (args.dest / "increment.json").open("x") as f:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), file=f)
    print("Partial only", args.groups, version["batch"])


if __name__ == "__main__":
    main()
