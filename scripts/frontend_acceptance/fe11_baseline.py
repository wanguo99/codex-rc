"""Independently trace the frozen FE0–10 inputs. Never grant a runtime verdict."""

import argparse
from collections import Counter, defaultdict
from functools import cache
import json
import re
import subprocess

from fe11_locations import independent_locations, interaction_locations


BASE = "68b918a5dd50b7dfe09cfb6b86717233c935f515"
INVENTORY = "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9"
BOOK = "docs/product-inventory/"
LEDGER = "docs/progress/"
RESULT = "已验证通过"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8")


@cache
def tree(commit):
    require(re.fullmatch("[a-f0-9]{40}", commit), f"Expected commit ID {commit}")
    files = {}
    for row in git("ls-tree", "--full-tree", "-r", commit).splitlines():
        metadata, path = row.split("\t", 1)
        files[path] = metadata.split()[-1]
    return files


@cache
def lines(blob):
    return git("cat-file", "blob", blob).splitlines()


def rows(path):
    for line in git("show", BASE + ":" + path).splitlines():
        yield json.loads(line)


def index(records):
    result = {}
    for row in records:
        key = row["id"]
        require(key not in result, f"Duplicate {key}")
        result[key] = row
    return result


def domains(kind, prefix):
    return index(entry for n in range(1, 25) for entry in rows(f"{BOOK}{kind}/{prefix}{n:02}.jsonl"))


def check_range(commit, ref):
    path, nums = ref.rsplit(":", 1)
    start, _, end = nums.partition("-")
    blob = tree(commit).get(path)
    require(blob and 0 < int(start) <= int(end or start) <= len(lines(blob)), f"{commit} {ref}")


def check_sources(definitions):
    """Use the recorded revision for each pointer, including branch-only tests."""
    pins = json.loads(git("show", BASE + ":" + BOOK + "baseline.json"))
    counters = Counter()
    for item in definitions:
        for field in ("frontend", "backend", "sources", "checks"):
            for ref in item.get(field, []):
                commit = item.get("revision", pins["review014c2f5e"])
                if ref.startswith("docs/web-feature-inventory/"):
                    commit = pins["frontendAccepted"]
                if ref.startswith(("scripts/rust", "scripts/test-rust", "rust/")):
                    commit = pins["backend"]
                check_range(commit, ref)
                counters[item["id"][0] + "." + field] += 1
    return counters


def check_primary(active):
    """Recalculate FE1–9 ownership. Reused lines count once per suite reference."""
    owned = set()
    checks = Counter()
    for n in range(1, 10):
        cases = rows(f"{LEDGER}frontend-fe{n}.jsonl")
        snapshot = next(cases)
        commit = snapshot.get("verificationCommit", snapshot["commit"])
        for item in cases:
            if item["record"] != "interaction" or not item["owner"].startswith(f"FE{n}."):
                continue
            key = item["id"]
            require(key not in owned and key in active, f"Unowned or duplicated {key}")
            owned.add(key)
            for source in item.get("anchors", []):
                check_range(snapshot["commit"], source)
            for groups in [*item["checks"].values(), item.get("additional", {})]:
                for run in groups.values():
                    for path, numbers in run.items():
                        for line in numbers:
                            check_range(commit, f"{path}:{line}")
                            checks[f"FE{n}"] += 1
    require(active == owned, "Missing primary W records")
    return checks


def source_diff(commit, paths):
    frozen = tree(BASE)
    original = tree(commit)
    missing = sorted(set(paths) - frozen.keys())
    changed = sorted(path for path in paths if path in frozen and original.get(path) != frozen[path])
    return missing, changed


def pair_ids(item, engine, reports):
    """The two original scenario recorders encode actions rather than literal W IDs."""
    if item["entry"] == "pair_probe":
        real = [r for r in reports if r["mode"] == item["backend"]]
        require(sorted(r["targets"] for r in real) == [1, 2], "Missing order probe target count")
        moves = [("down", False), ("up", False), ("drag", False), ("drag", True)]
        ids = {"W09-106", "W09-107", "W09-116", "W09-199", "W09-200", "W09-225"}
        if engine == "chromium":
            moves.append(("touch", True))
            ids.add("W09-117")
        for row in real:
            require([(v["action"], v["narrow"]) for v in row["moves"]] == moves, "Incomplete order actions")
        return ids
    ids = {c["id"] for r in reports for c in r["checks"]}
    if item["entry"] == "receipt_parallel_pair":
        require(
            {"FE6.parallel.probe", "FE6.parallel.auto", "FE6.parallel.cancel"} <= ids,
            "Missing receipt checks",
        )
        return {"W21-102", "W21-159"}
    return {m[1] for name in ids if (m := re.match(r"^(W[0-9]{2}-[0-9]{3})(?![0-9])", name))}


def pair_records():
    by_stage = defaultdict(dict)
    for path in tree(BASE):
        if not path.startswith(LEDGER + "frontend-fe10-") or not path.endswith(".jsonl"):
            continue
        archive = rows(path)
        build = next(archive)
        if "summary" not in build:
            continue
        for n, item in enumerate(archive, 2):
            ref = f"{path.removeprefix(LEDGER)}:{n}"
            for variant in item["variants"]:
                for engine in variant["engines"]:
                    for key in pair_ids(item, engine, variant["reports"]):
                        table = by_stage[key, build["stage"]]
                        table.setdefault(ref, (build["commit"], item["backend"], set()))[2].add(engine)
    return by_stage


def pair_scope(key, update, records):
    """Resolve each service and engine to its own build before comparing the stage union."""
    evidence = update["evidence"]
    observed = {(service, engine) for service, engines in evidence["observed"].items() for engine in engines}
    same_build = set()
    all_runs = set()
    require(records.keys() == set(evidence["references"]), f"Stale pair reference {key}")
    for commit, service, engines in records.values():
        all_runs.update((service, engine) for engine in engines)
        if commit == update["commit"]:
            same_build.update((service, engine) for engine in engines)
    require(observed == all_runs, f"Missing service observation {key}")
    return {
        "stage": evidence["stage"],
        "commits": sorted({commit for commit, _, _ in records.values()}),
        "atRecordedCommit": sorted({service for service, _ in same_build}),
        "otherBuildOnly": sorted({service for service, _ in observed - same_build}),
    }


def check_updates(key, progress, pairs):
    """Inspect the original update, without substituting current paths first."""
    observations, missing, provenance = set(), [], []
    stages = set()
    for update in progress["updates"]:
        evidence = update["evidence"]
        stage = evidence["stage"]
        require(stage not in stages and evidence["features"] == progress["features"], f"{key} {stage}")
        require(update["inventoryCommit"] == INVENTORY and update["locations"], f"Missing source {key}")
        stages.add(stage)
        for ref in update["locations"]:
            if ref.split(":", 1)[0] not in tree(update["commit"]):
                missing.append({"stage": stage, "commit": update["commit"], "path": ref})
            elif ":" in ref:
                check_range(update["commit"], ref)
        if evidence.get("observed"):
            observations.update(evidence["observed"])
            provenance.append(pair_scope(key, update, pairs.pop((key, stage))))
    return "+".join(sorted(observations)) or "none", missing, provenance


def audit():
    require(
        git("rev-parse", BASE + ":" + BOOK[:-1]) == git("rev-parse", INVENTORY + ":" + BOOK[:-1]),
        "Historical inventory tree mismatch",
    )
    features = domains("features", "F")
    definitions = domains("interactions", "W")
    links = index(rows(BOOK + "mappings/interaction-feature.jsonl"))
    independent = index(rows(BOOK + "mappings/independent.jsonl"))
    f_evidence = index(rows(BOOK + "acceptance/feature.jsonl"))
    w_evidence = index(rows(BOOK + "acceptance/interaction.jsonl"))
    progress = index(rows(LEDGER + "frontend.jsonl"))
    require(features.keys() == f_evidence.keys() and len(features) == 1442, "F identifiers differ")
    require(
        definitions.keys() == links.keys() == w_evidence.keys() == progress.keys()
        and len(definitions) == 7158,
        "W identifiers differ",
    )
    active = {k for k, d in definitions.items() if d.get("life", "生效") == "生效"}
    require(len(active) == 7152, "Wrong active W set")
    pinned = tree(BASE)
    static_f = independent_locations(features, independent, lambda path: lines(pinned[path]))
    pairs = pair_records()
    linked = defaultdict(list)
    retired = {}
    w_rows = []
    for key, definition in definitions.items():
        item = progress[key]
        require(item["inventoryCommit"] == INVENTORY, f"Wrong inventory {key}")
        require({"id": key, **item["acceptance"]} == w_evidence[key], f"Stale evidence {key}")
        targets = links[key]["features"]
        require(
            targets
            and targets == item["features"]
            and len(targets) == len(set(targets))
            and set(targets) <= features.keys()
            and item["life"] == definition.get("life", "生效"),
            f"Stale linkage {key}",
        )
        if key not in active:
            follow = definition["successors"]
            require(
                item["life"] == "已替换"
                and not item["updates"]
                and follow
                and len(follow) == len(set(follow))
                and set(follow) <= active
                and item["acceptance"]["follow"] == follow,
                f"Broken successor {key}",
            )
            retired[key] = follow
            w_rows.append({"id": key, "features": targets, "successors": follow})
            continue
        for target in targets:
            linked[target].append(key)
        observed, absent, pair_sources = check_updates(key, item, pairs)
        latest = item["updates"][-1]
        locations = latest["locations"]
        missing, changed = source_diff(latest["commit"], locations)
        latest_services = next(
            (
                entry["atRecordedCommit"]
                for entry in pair_sources
                if entry["stage"] == latest["evidence"]["stage"]
            ),
            [],
        )
        w_rows.append(
            {
                "id": key,
                "features": targets,
                "original": item["acceptance"]["verdict"],
                "recorded": latest["status"],
                "product": latest["commit"],
                "lastEvidence": latest["evidence"]["references"][0],
                "fe10Services": observed,
                "servicesAtLastUpdate": "+".join(latest_services) or "none",
                "pairSources": pair_sources,
                "missingAtRecordedCommit": absent,
                "pathsMoved": missing,
                "allMoved": len(missing) == len(locations),
                "pathsChanged": changed,
                "mapped": interaction_locations(key, definition["transport"], locations, pinned.keys()),
            }
        )
    require(not pairs, "Unreferenced service observation")
    require(features.keys() - linked.keys() == independent.keys(), "Unaccounted independent F")
    f_rows = [
        {
            "id": key,
            "frontendReference": bool(value["frontend"]),
            "interactions": linked.get(key, []),
            "independentAnchor": static_f.get(key),
            "original": f_evidence[key]["verdict"],
        }
        for key, value in features.items()
    ]
    checked = [r for r in w_rows if r["id"] in active]
    return {
        "baseline": BASE,
        "inventory": INVENTORY,
        "features": len(features),
        "withActiveW": len(linked),
        "withFrontendReference": sum(r["frontendReference"] for r in f_rows),
        "independentFrontend": len(static_f),
        "activeW": len(checked),
        "retired": retired,
        "activeLinks": sum(len(r["features"]) for r in checked),
        "definitionLineReferences": check_sources([*features.values(), *definitions.values()]),
        "primaryLineReferences": check_primary(active),
        "updates": sum(len(r["updates"]) for r in progress.values()),
        "missingAtRecordedCommit": {
            r["id"]: r["missingAtRecordedCommit"] for r in checked if r["missingAtRecordedCommit"]
        },
        "lastProductCommits": Counter(r["product"] for r in checked),
        "historical": Counter(r["recorded"] for r in checked),
        "originalPartial": Counter(r["recorded"] for r in checked if r["original"] == "部分验证"),
        "fe10ServicesIncludingRefusals": Counter(r["fe10Services"] for r in checked),
        "fe10ServicesAmongRecordedPass": Counter(
            r["fe10Services"] for r in checked if r["recorded"] == RESULT
        ),
        "servicesAtLastUpdate": Counter(r["servicesAtLastUpdate"] for r in checked),
        "multipleBuildUpdates": sum(len(v["commits"]) > 1 for r in checked for v in r["pairSources"]),
        "serviceOnOtherBuildOnly": [
            {"id": r["id"], "stage": v["stage"], "services": v["otherBuildOnly"]}
            for r in checked
            for v in r["pairSources"]
            if v["otherBuildOnly"]
        ],
        "anyMoved": sum(bool(r["pathsMoved"]) for r in checked),
        "allMoved": sum(r["allMoved"] for r in checked),
        "anyMovedOrChanged": Counter(r["recorded"] for r in checked if r["pathsMoved"] or r["pathsChanged"]),
    }, f_rows + w_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jsonl", action="store_true", help="export all F/W records, including successors")
    args = parser.parse_args()
    summary, records = audit()
    if args.jsonl:
        for item in records:
            print(json.dumps(item, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
