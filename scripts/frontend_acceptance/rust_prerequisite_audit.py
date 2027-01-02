"""Trace FE10.2 Rust gap evidence offline, without changing historical W outcomes.

Run after review_ledger.py for source, binary and archive verification. A related
check confirms an earlier gate only. Neither related nor prerequisite checks are
direct observations of the requested W. --jsonl emits one object per FE10.2 gap.
"""

import argparse
from collections import Counter, defaultdict
import json
import re

from matrix import PROGRESS, index, require
from pair_evidence import ENGINES, PAIR_ARCHIVES, Scenario, identities, read_reports, variants, w_ids


EXPECTED = Counter(direct=147, prerequisite=301, related=758, unlinked=16)


def paired_index(archives):
    """Keep each backend, variant and assertion separate, including service-only checks."""
    refs = defaultdict(lambda: defaultdict(dict))
    checks = defaultdict(list)
    rows = {}
    for path, (snapshot, *pairs) in archives.items():
        require(snapshot["stage"] == "FE10.2", "Wrong pair archive")
        for line, row in enumerate(pairs, 2):
            case = Scenario.from_record(row)
            ref = f"{path.name}:{line}"
            key = (snapshot["commit"], case.name)
            require(row["record"] == "pair" and key not in rows, f"Duplicate or wrong pair {ref}")
            rows[key] = ref
            for engine, reports in variants(row).items():
                for identifier in w_ids(case, engine, reports):
                    refs[identifier][case.backend].setdefault(ref, []).append(engine)
            if case.backend != "rust":
                continue
            for group, variant in enumerate(row["variants"], 1):
                base = dict(
                    reference=ref,
                    commit=snapshot["commit"],
                    scenario=case.name,
                    variant=group,
                    engines=variant["engines"],
                )
                if case.entry == "pair_probe":
                    # Its H114 and H016 move records have no individual check IDs.
                    checks[ref].append(dict(base, source="order_checks"))
                for number, report in enumerate(variant["reports"], 1):
                    for field in ("checks", "serviceChecks"):
                        for slot, check in enumerate(report.get(field, ()), 1):
                            checks[ref].append(
                                dict(base, source=field, report=number, slot=slot, assertion=check)
                            )
    return refs, checks, rows


def previous_index(history):
    anchors, pairs = {}, {}
    for name, records in history.items():
        for number, record in enumerate(records, 1):
            ref = f"{name}:{number}"
            if record["record"] in ("interaction", "probe"):
                anchors[ref] = record
            if record["record"] == "pair" and record["backend"] == "rust":
                key = name, record["id"]
                require(key not in pairs, f"Duplicate historical pair {ref}")
                pairs[key] = (ref, record["checks"])
    return anchors, pairs


def previous_scenario(label):
    # Early pair IDs predate Scenario.name. Match aliases explicitly rather than
    # accepting any case with the same descriptive text.
    require(label.startswith("rust-"), "Expected a historical Rust case")
    name = label.removeprefix("rust-")
    case = name.removesuffix("-narrow")
    entry = {
        "orig-off": "terminal_pair",
        "async-answers-dock": "interaction_async_answers_pair",
        "async-answers-inline": "interaction_async_answers_pair-inline",
        "approvals-mcp": "interaction_approvals_pair-family-mcp",
        "approvals-writeStdin": "interaction_approvals_pair-family-writeStdin",
    }.get(case, case.replace("@", "-case-"))
    return entry + name[len(case) :] + "-rust"


def trace_previous(previous, pairs, related, commit, checks, rows):
    for anchor, identifier in related.items():
        label, _, number = anchor.rpartition("#")
        old = pairs.get((previous.partition(":")[0], label))
        require(
            old and re.fullmatch(r"[1-9]\d*", number) and int(number) <= len(old[1]),
            f"Invalid previous Rust check {previous} {anchor}",
        )
        expected = old[1][int(number) - 1]
        require(expected["id"] == identifier, f"Different previous marker {anchor}")
        ref = rows.get((commit, previous_scenario(label)))
        # Retain the original scope, caller, input and viewport. A matching
        # label in a different scenario, build or report is insufficient.
        found = [c for c in checks.get(ref, ()) if c["source"] == "checks" and c["assertion"] == expected]
        require(found, f"No same-build Rust gate {previous} {anchor}")
        for match in found:
            yield dict(match, previousPair=old[0], previousAnchor=anchor)


def trace_gap(identifier, update, paired, earlier):
    refs, checks, rows = paired
    anchors, pairs = earlier
    evidence = update["evidence"]
    previous = evidence["previous"]
    require(anchors.get(previous, {}).get("id") == identifier, f"Wrong historical W for {identifier}")
    services = refs.get(identifier, {})
    observed = {
        service: [e for e in ENGINES if any(e in engines for engines in seen.values())]
        for service, seen in services.items()
    }
    require(
        "python" in services
        and observed == evidence["observed"]
        and Counter(evidence["references"]) == Counter(ref for seen in services.values() for ref in seen),
        f"Direct references or browser mismatch for {identifier}",
    )
    commit = update["commit"]
    direct = services.get("rust", {})
    gate = evidence.get("rustPrerequisite")
    matches = []
    if direct:
        require(gate is None, f"Both direct and prerequisite for {identifier}")
        kind = "direct"
        for ref, engines in direct.items():
            for record in checks[ref]:
                if record["source"] == "order_checks":
                    selected = [e for e in record["engines"] if e in engines]
                    if selected:
                        matches.append(dict(record, engines=selected))
                elif record["source"] == "checks" and identifier in identities([record["assertion"]]):
                    matches.append(record)
        require(matches, f"Missing direct Rust assertion for {identifier}")
    elif gate is not None:
        kind = "prerequisite"
        matches = [
            c
            for c in checks.get(gate["reference"], ())
            if c["commit"] == commit
            and c.get("assertion", {}).get("id") == gate["id"]
            and c["assertion"]["scope"] == gate["scope"]
        ]
        require(matches, f"Missing same-build Rust prerequisite for {identifier}")
    else:
        related = anchors[previous].get("relatedPair", {})
        matches = list(trace_previous(previous, pairs, related, commit, checks, rows))
        kind = "related" if matches else "unlinked"
    return dict(id=identifier, kind=kind, commit=commit, previous=previous, observations=matches)


def audit(progress, archives, history):
    paired = paired_index(archives)
    earlier = previous_index(history)
    result = []
    for key, item in progress.items():
        stages = [entry for entry in item["updates"] if entry["evidence"]["stage"] == "FE10.2"]
        require(len(stages) <= 1, f"Duplicate FE10.2 W {key}")
        if stages and stages[0]["status"] == "存在功能差距":
            result.append(trace_gap(key, stages[0], paired, earlier))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jsonl", action="store_true")
    args = parser.parse_args()
    archives = {path: read_reports(path) for path in PAIR_ARCHIVES}
    history = {
        path.name: read_reports(path)
        for path in [
            *PROGRESS.parent.glob("frontend-fe[1-9].jsonl"),
            PROGRESS.with_name("frontend-fe10-1.jsonl"),
        ]
    }
    results = audit(index(read_reports(PROGRESS)), archives, history)
    counts = Counter(row["kind"] for row in results)
    require(counts == EXPECTED, f"FE10.2 Rust evidence distribution changed {counts}")
    related = sum(len(r["observations"]) for r in results if r["kind"] == "related")
    require(related == 1544, f"FE10.2 related assertion count changed {related}")
    if args.jsonl:
        for row in results:
            print(json.dumps(row, ensure_ascii=False))
    else:
        print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
