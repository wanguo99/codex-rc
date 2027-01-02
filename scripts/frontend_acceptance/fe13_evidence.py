"""Recheck an FE13 A/B manifest and export a per-W observation index, never a release verdict.

Each group supplies a private lab path relative to the repository, the ordered lists of
browser, replay and services run directory names (under lab/.local) and browser retry pairs.
Input order is significant for the last recorded attempt of each Python scenario.
For a full audit list every run in each lab, including unsuccessful retries.
Use the individual channel tools for subsets and a separate lab for unrelated probes.
Suite selections describe execution scope, independently of failures and eligibility.
An observation may be an HTTP trigger or a negative, derived or counterexample label.
An ineligible hit alone never supplies an observation. Python labels can overlap.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

from fe11_snapshot import encoded
import fe13_coverage as web
from fe13_coverage_runs import BROWSER, ENGINES, SUITES
from fe13_lab import verify
import fe13_replay_audit as history
import fe13_services_audit as services
from matrix import BOOK, ROOT, index, require

CORES = {"chromium": "C", "firefox": "F", "webkit": "W", "node": "N"}
GROUPS = ("A", "B")
LEVELS = ("直接", "间接", "触发", "未测")
INDEX_LEVELS = ("直接", "间接", "触发", "ineligibleOnly", "未测")
# These run_browser suites have no corresponding runner in the original frontend.
B_ONLY = {
    "interactions",
    "runtime",
    "recovery",
    "http",
    "review",
    "conversation",
    "tasks",
    "task-review",
    "usage",
    "delta",
}


def inventory(retired, book=BOOK):
    features = index(
        json.loads(line)
        for p in sorted((book / "features").glob("*.jsonl"))
        for line in p.read_bytes().splitlines()
    )
    mapping = index(map(json.loads, (book / "mappings/interaction-feature.jsonl").read_bytes().splitlines()))
    live = sorted(mapping.keys() - retired.keys())
    require(len(features) == 1442 and len(live) == 7152 and len(retired) == 6, "Review inventory scope")
    reverse = {key: set() for key in features}
    for key in live:
        for feature in mapping[key]["features"]:
            require(feature in reverse, "Unknown feature")
            reverse[feature].add(key)
    return live, reverse


def observed(live):
    return {key: {g: defaultdict(lambda: defaultdict(set)) for g in GROUPS} for key in live}


def browser(rows, group, evidence):
    require(evidence.keys() == CORES.keys(), "Incomplete browser audit")
    for engine, items in evidence.items():
        require(index(items).keys() == rows.keys(), "Active W mismatch")
        for item in items:
            kind = item["level"]
            require(kind in LEVELS, "Unknown evidence level")
            # The original audit keeps incomplete hits under 间接 for diagnosis.
            # Split those from eligible hits per scope, preserving the raw audit.
            if kind == "间接" and item.get("ineligibleHits") and not item.get("hits"):
                kind = "ineligibleOnly"
            rows[item["id"]][group]["web"][kind].add(engine)


def service(rows, details, channel):
    """Keep failure contexts separate and never credit a superseded attempt."""
    replay = channel == "replay"
    key, kind = ("job", "check") if replay else ("case", "W")
    latest = {}
    for item in details:
        if item["record"] != "pair":
            continue
        for group in GROUPS:
            if not replay and item[group] == {"latest": "absent"}:
                # The early-end counterexample has no B probe. An omitted
                # common case, even on a single engine, is still incomplete.
                case = (item[key], item["engine"])
                owners = {
                    g for g in GROUPS if any(case in services.catalog(g, mode) for mode in services.SETS)
                }
                require(owners == set(GROUPS) - {group}, "Required or unknown service case missing")
                continue
            sequence = item[group].get("attempts")
            require(sequence, "Unpaired service run")
            latest[group, item[key], item["engine"]] = sequence
    for item in details:
        if item["record"] != kind:
            continue
        wid = item.get("w" if replay else "id")
        if not wid:
            continue
        group, engine = item["group"], item["engine"]
        require(wid in rows and engine in CORES and engine != "node", "Unknown service anchor")
        sequence = latest.get((group, item[key], engine))
        require(sequence, "Service anchor has no attempt in this group")
        run, line, status = sequence[-1]
        if (run, line) != (item["run"], item["line"]) or status in {"failed", "absent"}:
            continue
        target = rows[wid][group][channel]
        flags = set(item.get("flags", ()))
        category = item["kind"]
        if category == "assertion" and flags:
            category = "qualified"
        # A probe can contain both positive and negative checks. Its condition
        # is context for each W, separate from the kind of that W's own check.
        if not replay and status not in {"assertions", category}:
            flags.add("case/" + status)
        if any(attempt[-1] == "failed" for attempt in sequence[:-1]):
            flags.add("retried")
        for label in {category, *flags}:
            target[label].add(engine)


def compact(rows):
    for key, groups in rows.items():
        row = {"id": key}
        for group, values in groups.items():
            row[group] = {
                channel: {
                    label: "".join(code for engine, code in CORES.items() if engine in engines)
                    for label, engines in sorted(evidence.items())
                }
                for channel, evidence in values.items()
            }
        yield row


def feature_counts(features, ids):
    counts = Counter(all=0, some=0, none=0, withoutW=0)
    for members in features.values():
        if not members:
            counts["withoutW"] += 1
        elif members <= ids:
            counts["all"] += 1
        elif members & ids:
            counts["some"] += 1
        else:
            counts["none"] += 1
    return counts


def describe(rows, features):
    """All metrics count distinct IDs. Only 'web' measures browser-assertion eligibility."""
    result = {}
    browsers = set(ENGINES)
    for group in GROUPS:
        metrics = defaultdict(set)
        for name in ("webDirect", "webThree", "nodeDirect", "anyPythonLabel"):
            metrics[name] = set()
        for level in INDEX_LEVELS:
            metrics["bestIncludingNode/" + level] = set()
        for wid, groups in rows.items():
            entry = groups[group]
            direct = entry["web"].get("直接", set())
            if direct & browsers:
                metrics["webDirect"].add(wid)
            if browsers <= direct:
                metrics["webThree"].add(wid)
            if "node" in direct:
                metrics["nodeDirect"].add(wid)
            for level in INDEX_LEVELS:
                if entry["web"].get(level):
                    metrics["bestIncludingNode/" + level].add(wid)
                    break
            for channel in ("replay", "services"):
                if entry.get(channel):
                    metrics["anyPythonLabel"].add(wid)
                    for label in entry[channel]:
                        metrics[channel + "/" + label].add(wid)
        metrics["webDirectWithPythonLabel"] = metrics["webDirect"] & metrics["anyPythonLabel"]
        metrics["anyObservation"] = metrics["anyPythonLabel"].union(
            *(metrics["bestIncludingNode/" + level] for level in ("直接", "间接", "触发"))
        )
        metrics["noObservation"] = rows.keys() - metrics["anyObservation"]
        result[group] = {
            name: dict(interactions=len(ids), features=feature_counts(features, ids))
            for name, ids in sorted(metrics.items())
        }
    return result


def directory(lab, name):
    require(isinstance(name, str) and Path(name).name == name and name not in {"", ".", ".."}, "Bad run name")
    return lab / ".local" / name


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate manifest key")
    return result


def validate_manifest(manifest):
    """Require explicit batches before web.reconcile can auto-discover any directories."""
    require(isinstance(manifest, dict) and set(manifest) == set(GROUPS), "Expected both groups")
    fields = {"lab", "browser", "replay", "services"}
    for group, request in manifest.items():
        require(
            isinstance(request, dict) and fields <= request.keys() <= fields | {"retry"},
            "Invalid manifest fields",
        )
        name = request["lab"]
        require(
            isinstance(name, str) and name.startswith(".local/") and ".." not in Path(name).parts,
            "Expected repository-relative private lab",
        )
        lab = ROOT / name
        browsers = set()
        for channel, prefix in (
            ("browser", "fe-"),
            ("replay", f"fe13-replay-{group}-"),
            ("services", f"fe11-{group}-"),
        ):
            names = request[channel]
            require(isinstance(names, list) and names, "Expected nonempty run array")
            selected = set()
            for value in names:
                require(isinstance(value, str), "Expected run name")
                if channel == "browser":
                    value = value.removeprefix(".local/")
                run = directory(lab, value)
                require(value.startswith(prefix) and run not in selected, "Invalid or repeated run")
                selected.add(run)
            if channel == "browser":
                browsers = selected
        retries = request.get("retry", [])
        require(isinstance(retries, list), "Expected retry array")
        for pair in retries:
            require(isinstance(pair, list) and len(pair) == 2, "Expected retry pair")
            for value in pair:
                require(
                    isinstance(value, str) and directory(lab, value.removeprefix(".local/")) in browsers,
                    "Retry outside selected browser runs",
                )


def check_run_folders(manifest, channels=("browser", "replay", "services")):
    """A complete task selection can still omit a whole attempt in a second folder."""
    prefixes = {"browser": "fe-", "replay": "fe13-replay-", "services": "fe11-"}
    for group, request in manifest.items():
        local = ROOT / request["lab"] / ".local"
        require(local == local.resolve() and local.is_dir(), "Expected private lab results")
        entries = list(local.iterdir())
        for channel in channels:
            expected = {Path(name).name for name in request[channel]}
            found = set()
            for path in entries:
                if not path.name.startswith(prefixes[channel]):
                    continue
                require(not path.is_symlink(), "Linked run directory")
                if path.is_dir():
                    found.add(path.name)
            require(found == expected, f"Missing or unlisted {group} {channel} runs")


def expected_suites(group):
    """A pure Node suite needs one run. Mixed suites still need each browser."""
    require(group in GROUPS, "Unknown group")
    required = SUITES.difference(BROWSER)
    if group == "A":
        required -= B_ONLY
    browsers = "".join(CORES[name] for name in ENGINES)
    return {suite: CORES["node"] if suite in web.NODE_SUITES else browsers for suite in sorted(required)}


def group_selection(group, runs):
    required = expected_suites(group)
    selected = defaultdict(set)
    for run in runs.values():
        suite = run["suite"]
        if suite in BROWSER:
            continue
        require(suite in required and run["engine"] in ENGINES, "Unexpected suite or engine")
        if not run["filtered"] and "diagnostic" not in run:
            selected[suite].add("node" if suite in web.NODE_SUITES else run["engine"])
    for suite, expected in required.items():
        actual = "".join(code for engine, code in CORES.items() if engine in selected[suite])
        require(actual == expected, f"Incomplete {group} {suite} selection")
    return required


def coverage(lab, runs, group):
    """Verify all planned selections, independently of their outcome."""
    files = set((lab / "docs/web-feature-inventory/tests").rglob("*.test.mjs"))
    require(len(files) == 215, "Review history registry")
    totals = {}
    for engine in ENGINES:
        chosen = set()
        workspace = False
        for run in runs.values():
            if run["engine"] != engine or "diagnostic" in run:
                continue
            args = run["args"]
            if run["suite"] == "workspace" and not run["filtered"] and "--conditions" in args:
                workspace = True
            if run["suite"] != "history" or not {"--conditions", "--cases"} <= set(args):
                continue
            if "--owner" in args or "--priority" in args:
                continue
            tokens = args[args.index("--match") + 1].split(",") if "--match" in args else [""]
            chosen.update(p for p in files if any(t in p.name for t in tokens))
        require(chosen == files and workspace, f"Incomplete {engine} history or workspace selection")
        totals[engine] = len(chosen)
    return totals, group_selection(group, runs)


def runtime_versions(nodes, services_versions, replay_versions):
    """Only Python fixtures record the browser's actual version. Web runs record Node."""
    require(
        set(nodes) == set(GROUPS) and len(nodes["A"]) == 1 and nodes["A"] == nodes["B"] and all(nodes["A"]),
        "Missing or mixed Node versions in browser runs",
    )
    require(
        set(services_versions) == set(ENGINES)
        and all(services_versions.values())
        and services_versions == replay_versions,
        "Missing or mixed Python fixture browser versions",
    )
    return dict(webNode=next(iter(nodes["A"])), pythonBrowsers=services_versions)


def check_sources(summary, channel):
    """Apply the same source checks to a fresh audit and its published projection."""
    audit = summary[channel]
    require(audit["exit"] in (0, 1), "Incomplete Python audit")
    require(audit["checkout"] == summary["checkout"], "Different Python candidate")
    require(audit["groups"].keys() == set(GROUPS), "Expected both Python audit groups")
    if channel == "replay":
        require(audit.get("archives") == history.ARCHIVES, "Different FE10 replay archives")
    contract = ("backend", "backendTree", "matrix", "matrixSha256")
    for group in GROUPS:
        source = summary["groups"][group]["source"]
        candidate = audit["groups"][group]
        require(all(audit.get(k) == source[k] for k in contract), "Different Python audit contract")
        if channel == "replay":
            require(candidate["source"] == source, "Mixed A/B replay evidence")
            continue
        for key in contract:
            require(candidate.get(key, source[key]) == source[key], "Mixed A/B build evidence")
        for key in (
            "frontend",
            "tree",
            "publicFiles",
            "compressedFiles",
            "manifestSha256",
            "compressedSha256",
        ):
            require(candidate.get(key) == source[key], "Mixed A/B build evidence")


def audit_exit(summary):
    return int(
        any(summary[name]["exit"] for name in ("replay", "services"))
        or any(set(group["runStates"]) != {"complete"} for group in summary["groups"].values())
    )


def collect(commit, manifest):
    validate_manifest(manifest)
    check_run_folders(manifest)
    batches = {"services": {}, "replay": {}}
    summary = dict(checkout=commit, engines=CORES, groups={})
    nodes = {}
    rows = None
    for group in GROUPS:
        request = manifest[group]
        lab = ROOT / request["lab"]
        report, links = web.reconcile(lab, request.get("retry", ()), names=request["browser"])
        source = report["source"]
        require(source["group"] == group and source["checkout"] == commit, "Candidate mismatch")
        retired = report["retired"]
        require(summary.setdefault("retired", retired) == retired, "Successor mismatch")
        live, linked = inventory(retired, lab / "docs/product-inventory")
        if rows is None:
            features = linked
            rows = observed(live)
        require(live == list(rows) and linked == features, "Different A/B inventories")
        browser(rows, group, links)
        runs = report["runs"]
        nodes[group] = {r.get("node") for r in runs.values() if "diagnostic" not in r}
        history_files, selections = coverage(lab, runs, group)
        summary["groups"][group] = dict(
            source=source,
            historyFiles=history_files,
            suiteSelections=selections,
            browser=report["summary"],
            runStates=Counter(item["state"] for item in runs.values()),
            manifestDigest=sha256(encoded(sorted(item["sha256"] for item in runs.values()))).hexdigest(),
        )
        for channel, batch in batches.items():
            batch[group] = [directory(lab, name) for name in request[channel]]
        require(verify(lab) == source, "Lab changed")
    for channel, batch in batches.items():
        if channel == "replay":
            audit, details, _ = history.audit(commit, batch, require_all=True)
        else:
            audit, details = services.audit(commit, batch, required=services.SETS)
        summary[channel] = audit
        check_sources(summary, channel)
        service(rows, details, channel)
    summary["runtimeVersions"] = runtime_versions(
        nodes, summary["services"]["versions"], summary["replay"]["versions"]
    )
    summary["distinct"] = describe(rows, features)
    summary["exit"] = audit_exit(summary)
    data = b"".join(encoded(row) for row in compact(rows))
    summary["indexSha256"] = sha256(data).hexdigest()
    check_run_folders(manifest)
    return summary, data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        require(out.is_relative_to(ROOT / ".local") and not out.exists(), "Use a new private output")
        summary, data = collect(
            args.commit, json.loads(args.manifest.read_bytes(), object_pairs_hook=unique_object)
        )
        out.mkdir(parents=True, mode=0o700)
        (out / "observations.jsonl").write_bytes(data)
        (out / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        )
        print(
            "Observation index only. Review all failures and limitations separately.", summary["indexSha256"]
        )
    except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
        print(f"Evidence rejected ({type(exc).__name__})", file=sys.stderr)
        return 2
    return summary["exit"]


if __name__ == "__main__":
    sys.exit(main())
