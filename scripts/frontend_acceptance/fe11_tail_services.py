"""Audit the ninth (54+42) or tenth (36+12) build's follow-ups per backend.

Pass directories in order B standard, B supplemental, D standard, D supplemental.
This does not substitute for the complete eighth build comparison.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from fe11_comparison import compact, encode
from fe11_service_review import classify_failure, complete_lines, inputs, successful
from matrix import require
from pair_evidence import read_reports, resources

NINE = "9a6b3eb9054b0a53fbc4e7b03a20eef9bd8d80c4"
NINTH_MANIFEST = "817c8c7d311f635afd7227b4d9b2524ae4ec24f92674a72dc7143959153c678f"


TEN = "a739f6876b80bd2afe03dad3f58fd4d906fbc999"
TENTH_MANIFEST = "00b9d617e2adb6cff79951ffd299e40f3151ac7ff8cb50c99f87dec7a032b189"
BINARIES = {
    NINE: "5ca54fc5986f5cc098572ed70822a6501e87964420ff546d6a871c4cf1766548",
    TEN: "76bad036f3f5ce2b968ff4925ed657b8226760f9769a16985ee08dda5d39f6b6",
}


def subset(group, extra, commit=NINE):
    suites = {"pending"} if extra else {"clients", "interaction", "plan", "report"}
    size = 42 if extra else 54
    if commit == TEN:
        suites = {"panels"} if extra else {"clients", "interaction"}
        size = 12 if extra else 36
    selected = {k: p for k, p in inputs(group, extra).items() if p.suite in suites}
    require(len(selected) == size, "Changed follow-up profile")
    return selected


def results(folder, group, extra, binary, commit):
    expected = subset(group, extra, commit)
    root = folder.parent.parent
    assets = resources(root / "frontend/dist")
    require(
        assets["manifestSha256"] == (NINTH_MANIFEST if commit == NINE else TENTH_MANIFEST), "Wrong candidate"
    )
    snap = dict(group=group, selected=len(expected), **assets)
    if extra:
        snap["supplement"] = True
    if group == "D":
        snap["rustSha256"] = binary
    require(
        json.loads((folder / "snapshot.json").read_bytes()) == snap,
        "Wrong follow-up group, binary or resources",
    )
    for row in complete_lines(folder / "results.jsonl", False):
        key = (row["name"], row["engine"])
        require(key in expected, "Unknown or duplicate follow-up")
        probe = expected.pop(key)
        require(row["args"] == list(probe.args), "Different arguments")
        stem = folder / "-".join(key)
        if row["status"] == "failed":
            require(not row.get("checks"), "Failed follow-up claims checks")
            file = stem.with_suffix(".jsonl")
            entry = dict(status="failed", **classify_failure(read_reports(file) if file.is_file() else []))
        else:
            require(row["status"] == "observed" and "reason" not in row, "Invalid worker report")
            log = stem.with_suffix(".log").read_text(errors="replace")
            require(not re.search("Traceback|handler failed|AssertionError|unhandled", log), "Fixture error")
            entry = successful(root, probe, key[1], row, read_reports(stem.with_suffix(".jsonl")), assets)
        yield dict(group=group, name=key[0], engine=key[1], **compact(entry))
    require(not expected, "Incomplete follow-up")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", choices=(NINE, TEN), required=True)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("runs", nargs=4, type=Path)
    args = parser.parse_args()
    binary = sha256(args.binary.read_bytes()).hexdigest()
    require(binary == BINARIES[args.commit], "Wrong Rust build")
    rows = [
        r
        for i, d in enumerate(args.runs)
        for r in results(d.resolve(strict=True), "BBDD"[i], bool(i % 2), binary, args.commit)
    ]
    counts = {g: Counter(r["status"] for r in rows if r["group"] == g) for g in "BD"}
    print(
        encode(
            dict(
                commit=args.commit,
                manifest=NINTH_MANIFEST if args.commit == NINE else TENTH_MANIFEST,
                binary=binary,
                counts=counts,
            )
        )
    )
    for r in sorted(rows, key=lambda r: (r["name"], r["engine"], r["group"])):
        print(encode(r))


if __name__ == "__main__":
    main()
