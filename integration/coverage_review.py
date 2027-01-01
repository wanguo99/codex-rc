"""IT519. Rebuild 017–023 from fixed evidence and count distinct tags, never pooled across versions."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re

from baseline_scope import read_rows
from batch import ROOT, read_pins, require
import coverage_018 as newer
import coverage_index as book
from message_states import unique
from observations import field
from order_023_seen_results import read
import recheck_coverage as earlier
import recheck_coverage_inputs as original
from scripts.build.common import digest

ARCHIVE = ROOT / "docs/acceptance/023/coverage-review.json"
TABLES = ROOT / "docs/comparison"
BATCHES = {
    "017": (),
    "018": newer.BASE,
    **{n: newer.INCREMENTS[n] for n in ("019", "020", "021", "022", "023")},
}


@lru_cache(maxsize=1)
def catalog(commit):
    features, owners = newer.inventory(commit)
    all_w = book.index(book.domains(commit, "interactions", "W"), "W")
    retired = set(all_w) - owners.keys()
    for code in retired:
        require(set(book.terminals(code, all_w)) <= owners.keys(), "Unresolved successor")
    require(all(len(set(ids)) == len(ids) for ids in owners.values()), "Duplicate W owner")
    return set(features), owners, retired


def table(path, kind, ids):
    rows = read_rows(path)
    require([r[kind] for r in rows] == sorted(ids), f"Duplicate, missing or unordered IDs in {path.name}")
    return {r[kind]: r for r in rows}


def group_summary(features, owners, refs, stops):
    """Only distinct, direct references earn partial credit. Stops and ownership never do."""
    known = features | owners.keys()
    require(refs.keys() <= known and stops <= known, "Inactive ID in index")
    require(all(p and len(p) == len(set(p)) for p in refs.values()), "Empty or duplicate reference")
    hits = refs.keys()
    linked = {owner for key in hits & owners.keys() for owner in owners[key]}
    totals = {}
    for name, ids in (("F", features), ("W", owners.keys())):
        seen = ids & hits
        total = sum(len(refs[k]) for k in seen)
        totals[name] = dict(
            partial=len(seen),
            absent=len(ids - seen),
            references=total,
            repeatedIDs=sum(len(refs[k]) > 1 for k in seen),
            excessReferences=total - len(seen),
            stopped=len(stops & ids),
            mixed=len(stops & seen),
        )
    totals["F"].update(indirect=len(linked - hits), noReference=len(features - linked - hits))
    return totals


def repeat_traces(rows):
    """Identical untagged diagnostic logs are possible. Never accept reused labelled evidence."""
    seen = {}
    matches = []
    for proof, scope, pointer, tagged, is_log in rows:
        if proof in seen:
            previous, first, old_tagged, old_log = seen[proof]
            require(
                is_log and old_log and scope == previous and not (tagged or old_tagged),
                "Reused trace or tagged log",
            )
            matches.append([first, pointer])
        else:
            seen[proof] = (scope, pointer, tagged, is_log)
    return matches


def inspect_logs(number, source, names, attempts, traces):
    states = defaultdict(Counter)
    for name in names:
        path = source / (name + ".jsonl")
        for i, line in enumerate(path.read_bytes().splitlines(), 1):
            row = json.loads(line, object_pairs_hook=unique)
            group = row["group"]
            require(
                attempts.setdefault(row["attempt"], (number, name)) == (number, name), "Cross-file attempt"
            )
            states[group][row["state"]] += 1
            if row["state"] != "passed":
                continue
            proof = row[
                "logSha256"
                if name.startswith("upload-paths-")
                else "traceSha256"
                if name.startswith("upload-") or name == "view-attachments"
                else "trace"
            ]
            scope = (number, group, row["case"], row["engine"], row["view"])
            tagged = any(re.match(r"[FW][0-9]{2}-[0-9]{3}", label) for label in row["checks"])
            traces.append((proof, scope, f"{number}/{name}#{i}", tagged, name.startswith("upload-paths-")))
    return states


def historical(matrix, pins, folder, rows, report):
    f, w = (read_rows(original.COMPARISON / (name + ".tsv")) for name in ("features", "interactions"))
    index = original.reconstruct(pins, matrix, f, w)
    require(report["rules"] == earlier.RULES and report["evidence"] == original.EVIDENCE, "Wrong 017 origin")
    require(report["tables"] == {p.name: digest(p) for p in folder.glob("*.tsv")}, "Changed recheck table")
    for g in matrix["groups"]:
        for key, item in rows.items():
            raw = index[g][key]
            expected = earlier.mark(raw) if key.startswith("W") else raw[2] + ("S" if raw[3] else "")
            require(item[g] == (expected or "—"), f"017 {g} wrong observation {key}")
    return index


def attributes(rows, g, old):
    refs = {}
    stops = {}
    for key, item in rows.items():
        if old is not None:
            r = old[g][key]
            pointers = [f"scenarios#{line}" for line in r[3]]
            stopping = [f"scenarios#{line}" for line in r[4]]
            if key.startswith("W"):
                pointers.extend(f"archive#{line}" for line in r[5] + r[6])
        else:
            pointers = field(item[g])
            stopping = field(item["停止" + g])
        if pointers:
            refs[key] = pointers
        if stopping:
            stops[key] = stopping
    return refs, stops


def review(number, names, attempts, traces, lookup=None):
    legacy = number == "017"
    source = ROOT / "docs/acceptance" / number
    folder = TABLES / ("recheck" if legacy else number)
    if legacy:
        pins, matrix = original.frozen()
    else:
        generated = newer.render(names, number)
        for file, text in generated.items():
            require((folder / file).read_bytes() == text.encode(), f"Different {number} {file}")
        pins = read_pins(ROOT / f"integration/batches/{number}.json")
        matrix = read(source / ("reading.json" if number == "020" else "matrix.json"))
    report = read(folder / "coverage.json")
    require(report["pins"] == pins and report["batch"] == matrix["batch"], "Wrong published sources")
    features, owners, retired = catalog(pins["main"])
    rows = table(folder / "features.tsv", "F", features) | table(
        folder / "interactions.tsv", "W", owners.keys()
    )
    require(all(field(rows[key]["归属F"]) == ids for key, ids in owners.items()), "Outdated W owners")
    old = historical(matrix, pins, folder, rows, report) if legacy else None
    states = {} if legacy else inspect_logs(number, source, names, attempts, traces)
    groups = {}
    common = set(rows)
    untouched = set(rows)
    for g in sorted(matrix["groups"]):
        refs, stops = attributes(rows, g, old)
        totals = group_summary(features, owners, refs, set(stops))
        if legacy:
            published = report["observations"][g]
            require(
                totals["W"]["partial"] == published["partial"]
                and totals["F"]["partial"] == published["Fdirect"],
                "017 total mismatch",
            )
            base = original.COMPARISON / "runtime" / g
            states[g] = Counter(r["结果"] for r in read_rows(base / "scenarios.tsv"))
            archive = read(source / ("archive-" + g) / "summary.json")
            totals["archive"] = dict(last=archive["latest"], retriesRecovered=archive["retryAfterFailure"])
            totals["W"]["pairedSubtotal"] = sum(bool(old[g][key][3]) for key in owners)
            totals["W"]["alsoLastAffected"] = sum(bool(old[g][key][9]) for key in refs.keys() & owners.keys())
        else:
            for kind in "FW":
                published = report["observations"][kind][g]
                require(
                    all(totals[kind][key] == count for key, count in published.items() if key != "gaps"),
                    f"Inconsistent {number} {g} {kind}",
                )
        totals["W"]["missingR1"] = sum(rows[k]["补验"] == "R1" for k in owners.keys() - refs.keys())
        if legacy:
            require(
                published["absentR1"] == totals["W"]["missingR1"]
                and published["alsoLatestFailed"] == totals["W"]["alsoLastAffected"]
                and published["S"] == totals["W"]["pairedSubtotal"],
                "017 evidence category drift",
            )
        else:
            require(
                totals["W"]["missingR1"] == report["observations"]["W"][g]["gaps"].get("R1", 0),
                "Wrong high priority gap",
            )
        groups[g] = dict(**totals, pairedStates=states[g])
        common.intersection_update(refs)
        untouched.difference_update(refs)
        if lookup:
            require(lookup in rows, "Inactive lookup ID")
            links = (
                owners[lookup]
                if lookup in owners
                else sorted(k for k in owners.keys() & refs.keys() if lookup in owners[k])
            )
            affected = old[g][lookup][9] if legacy and lookup in owners else []
            print(
                number,
                g,
                lookup,
                "partial" if lookup in refs else "absent",
                "|".join(refs.get(lookup, [])) or "—",
                "stop",
                "|".join(stops.get(lookup, [])) or "—",
                "owners" if lookup in owners else "relatedW",
                "|".join(links) or "—",
                "archiveLastFailure",
                "|".join(affected) or "—",
            )
    return dict(
        batch=matrix["batch"],
        main=pins["main"],
        index=digest(folder / "coverage.json"),
        features=len(features),
        active=len(owners),
        retired=len(retired),
        groups=groups,
        allIndexedGroups=len(common & owners.keys()),
        noIndexedGroup=len(untouched & owners.keys()),
    )


def build(lookup=None):
    attempts = {}
    traces = []
    batches = {n: review(n, names, attempts, traces, lookup) for n, names in BATCHES.items()}
    require(len({row["batch"] for row in batches.values()}) == len(batches), "Repeated batch")
    return dict(
        batches=batches,
        attempts018to023=len(attempts),
        passedRows018to023=len(traces),
        repeatedUntaggedLogs=repeat_traces(traces),
        fullCredits=0,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--id", help="Look up one active F or W and print references and stops")
    p.add_argument(
        "--export", type=Path, help="Create a new review file. Default verifies the published report."
    )
    args = p.parse_args()
    result = build(args.id)
    encoded = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if args.export:
        with args.export.open("x") as out:
            out.write(encoded)
    else:
        require(ARCHIVE.read_text() == encoded, "Review changed")
    for n, row in result["batches"].items():
        print(n, {g: data["W"]["partial"] for g, data in row["groups"].items()})
