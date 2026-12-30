"""Find independent records related to FE13.15; do not translate a check label into a verdict."""

from collections import defaultdict
from itertools import groupby
import json
import re

from batch import ROOT, git, require
from browser_matrix import verdict
from frontend_feedback_sources import CUTOFF, batch, content, checksum, doc

BASE = "docs/acceptance/"
# Extra scenarios (including ones without literal W labels) are deliberately
# separate from the observation's own checks. They often have different inputs.
CONTEXT = {
    21: "order order-settings appearance-settings archives-pins archives-copy current-order-settings current-appearance-settings current-archives-pins current-archives-copy",
    35: "blank-immediate blank-rendered",
    38: "registry-invite-delivery",
    43: "legacy-discovery-backoff",
    44: "goalcheck-dismissed",
    49: "ranks-seen",
}
TAG = re.compile(r"(?<![a-zA-Z0-9])W\d\d-\d{3}(?!\d)")


def ranges(lines):
    parts = []
    for _, rows in groupby(enumerate(sorted(set(lines))), lambda p: p[1] - p[0]):
        numbers = [line for _, line in rows]
        first, last = numbers[0], numbers[-1]
        parts.append(str(first) if first == last else f"{first}-{last}")
    return ",".join(parts)


def paths():
    names = git(ROOT, "ls-tree", "-r", "--name-only", CUTOFF, "--", BASE).decode().splitlines()
    return [p.removeprefix(BASE) for p in names if re.match(r"docs/acceptance/(00[1-9]|01[0-3])/", p)]


def markers(labels):
    return {m for label in labels for m in TAG.findall(label)}


def rows_for(path, raw):
    if path.endswith(".jsonl"):
        return [json.loads(line) for line in raw.splitlines()]
    # The repeat array has its own 1-based numbering. Preserve and check
    # the key of each explicit first-to-repeat link, including device type.
    obj = json.loads(raw)
    require(obj["batch"] == batch(path[:3])["batch"], "Different repeat batch")
    first = path[:4] + obj["suite"] + ".jsonl"
    source = content(BASE + first)
    require(obj["sources"] == {first[4:]: checksum(source)}, "Mismatched first capture")
    original = source.splitlines()
    rows = obj["repeat"]
    seen = set()
    for ref in obj["compared"] + obj["extra"]:
        i = ref["line"]
        require(i not in seen and 1 <= i <= len(rows) and ref["source"] == "repeat", "Wrong replay reference")
        seen.add(i)
        row = rows[i - 1]
        require(row["passed"] is ref["passed"], "Repeat result changed")

        def identity(r):
            return [r[k] for k in ("group", "case", "engine", "view")]

        require(identity(row) == ref["key"], "Wrong repeated profile")
        if "first" in ref:
            slot = ref["first"]
            require(
                1 <= slot <= len(original) and identity(json.loads(original[slot - 1])) == ref["key"],
                "Wrong first profile",
            )
    require(seen == set(range(1, len(rows) + 1)), "Unindexed repeated row")
    return rows


def summarize(items, watched):
    groups = defaultdict(list)
    received = defaultdict(list)
    stops = {}
    for i, row in items:
        groups[row["group"]].append((i, row["passed"]))
        for name in set(row["checks"]):
            if watched.intersection(markers([name])):
                received[name].append(i)
        if not row["passed"]:
            stops[i] = [row[k] for k in ("group", "engine", "view", "failure")]
    groups = {
        g: [sum(ok for _, ok in lines), len(lines), ranges(i for i, _ in lines)]
        for g, lines in groups.items()
    }
    report = dict(groups=groups)
    if stops:
        report["stops"] = stops
    if received:
        report["checks"] = {k: ranges(v) for k, v in sorted(received.items())}
    return report


def browser(found, files):
    """Keep distinct cases, batches, and files even when the same issue label recurs."""
    requested = {n: set(d["scope"]["reportedW"]) for n, d in found.items()}
    watched = set().union(*requested.values())
    cases = defaultdict(set)
    inputs = {}
    available = {}
    total = 0
    for path in files:
        if not (
            re.fullmatch(r"\d{3}/(?!exit-samples\.)[^/]+\.jsonl", path)
            or re.fullmatch(r"\d{3}/retests/[^/]+\.json", path)
        ):
            continue
        raw = content(BASE + path)
        rows = rows_for(path, raw)
        matrix = doc(batch(path[:3])["file"])
        per_case = defaultdict(list)
        for index, row in enumerate(rows, 1):
            verdict(row, matrix)
            name = row["case"]
            found_ids = watched.intersection(markers(row["checks"]))
            cases[name].update(found_ids)
            per_case[name].append((index, row))
        total += len(rows)
        inputs[path] = dict(sha256=checksum(raw), rows=len(rows))
        available[path] = per_case
    selected = set()
    for n, d in found.items():
        labels = {name: sorted(s & requested[n]) for name, s in cases.items() if s & requested[n]}
        contexts = CONTEXT.get(n, "").split()
        require(set(contexts) <= cases.keys(), "Context absent")
        d["browser"] = dict(caseLabels=labels, otherCases=contexts)
        selected.update([*labels, *contexts])
    output = defaultdict(dict)
    for p, grouped in available.items():
        for name, items in grouped.items():
            if name in selected:
                output[name][p] = summarize(items, watched)
    return dict(scannedRows=total, files=inputs, cases=output)
