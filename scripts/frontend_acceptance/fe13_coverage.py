"""Trace current A or B browser checks by W and engine. Observations are not acceptance verdicts.

python -B scripts/frontend_acceptance/fe13_coverage.py --lab .local/fe13/candidate-B --out .local/fe13/audit-B
# Pair a failed run with the new run made using its recorded args and PLAYWRIGHT_BROWSER.
# Add --replay fe-history-abc fe-history-def to the audit command above.
# Use --run NAME more than once or --manifest FILE for one run directory per line.
# Add --compact for an extra compact.json containing only hashes, counts and provenance.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shlex
from typing import NamedTuple

from condition_assertions import strip_probe
from fe11_browser import bases, reviewed_sites, validated_calls
from fe11_delta import PLAN, REVISED, SITES, SITES_SHA256, signatures
from fe11_snapshot import encoded
from fe13_coverage_runs import ENGINES, inspect_run, link_replays
from fe13_inventory import coverage_changes, inventory_commit
from fe13_lab import ledger, verify
from hits import (
    CURRENT,
    UPDATED,
    additional_hits,
    branch_replacements,
    read_cases,
    relocation,
    source_line,
)
from matrix import HISTORY, ROOT, index, read, require, validate
from run_browser import log_digests


SCOPES = (*ENGINES, "node")
NODE_SUITES = {"domain", "session-list", "auth-coordinator", "assets", "interactions", "runtime"}
NODE_FILES = {
    "frontend/tests/http-transport.mjs",
    "frontend/tests/commercial-ui/commands.test.mjs",
    "frontend/tests/commercial-ui/domain.test.mjs",
    "frontend/tests/commercial-ui/message-ownership.test.mjs",
    "frontend/tests/conversation/reading.test.mjs",
    "frontend/tests/conversation/streaming.test.mjs",
    "frontend/tests/conversation/reader.mjs",
    HISTORY + "proof-late-sync.test.mjs",
    HISTORY + "recovery-fixture.mjs",
    HISTORY + "system-pwa-notices.test.mjs",
    HISTORY + "workspace-statements.mjs",
    "scripts/frontend_acceptance/case_groups/early_worker.mjs",
}
# The archive and probe helper digests are checked in reviewed_sites(). These
# ranges run a VM, fake clocks or Vue callbacks in Node, even in a browser batch.
# Keep the injected result checks with the callback that actually executed them.
NODE_LINES = {
    HISTORY + "system-assets.test.mjs": range(154, 216),
    HISTORY + "system-pwa-cache.test.mjs": range(1, 257),
    HISTORY + "shared.test.mjs": range(93, 166),
    HISTORY + "refresh-visibility.test.mjs": range(7, 70),
    HISTORY + "paths/paths-late-remark.test.mjs": range(285, 327),
    "scripts/frontend_acceptance/case-probes.mjs": range(73, 121),
    "scripts/frontend_acceptance/condition-probes.mjs": range(935, 946),
    "scripts/frontend_acceptance/case_groups/early_assets.mjs": range(47, 72),
    "scripts/frontend_acceptance/case_groups/early_dispatch.mjs": range(56, 125),
    "scripts/frontend_acceptance/case_groups/early_overlays.mjs": range(38, 42),
    "scripts/frontend_acceptance/case_groups/early_proof.mjs": range(59, 205),
    "scripts/frontend_acceptance/case_groups/early_pwa_cache.mjs": range(3, 155),
}


class Sample(NamedTuple):
    meta: dict
    counts: Counter
    cases: dict
    extra: dict


def scope(meta, site):
    path, line = site.rsplit(":", 1)
    if meta["suite"] in NODE_SUITES or path in NODE_FILES or int(line) in NODE_LINES.get(path, ()):
        return "node"
    return meta["engine"]


def by_scope(samples, runs):
    # A Node process can inherit PLAYWRIGHT_BROWSER without ever launching a browser.
    grouped = {key: {} for key in SCOPES}
    for run, (meta, hits) in samples.items():
        parts = defaultdict(lambda: Sample(meta, Counter(), defaultdict(set), defaultdict(set)))
        for site, amount in hits.items():
            parts[scope(meta, site)].counts[site] = amount
        cases, extra = {}, {}
        read_cases(run, meta, cases)
        additional_hits(run, meta, hits, {}, extra)
        for kind, checks in (("cases", cases), ("extra", extra)):
            for key, locations in checks.items():
                for name, site in locations:
                    sample = parts[scope(meta, site)]
                    getattr(sample, kind)[key].add((name, site))
        for key, sample in parts.items():
            grouped[key][run] = sample
        runs[run.name]["observedLines"] = {key: len(v.counts) for key, v in parts.items()}
    return grouped


def delta_sites(frontend):
    """Locate each original check independently. An A checkout can lack entire B test files."""
    original = index(read("../progress/frontend-delta.jsonl"))
    require(
        set(original) == {v["id"] for v in read("acceptance/interaction.jsonl") if v.get("delta")},
        "Changed delta ID set",
    )
    raw = SITES.read_bytes()
    require(sha256(raw).hexdigest() == SITES_SHA256, "Changed archived assertion index")
    targets = {}
    for name, expected in json.loads(raw).items():
        require(name.startswith("frontend/tests/") and ".." not in Path(name).parts, "Invalid delta site")
        path = frontend / name.removeprefix("frontend/")
        actual = defaultdict(list)
        if path.is_file():
            for n, match in signatures(path.read_text().splitlines()).items():
                actual[match].append(n)
        for old, sig in expected.items():
            if name == PLAN:
                sig = REVISED.get(int(old), sig)
            match = actual.get(sig, [])
            key = f"{name}:{old}"
            targets[key] = f"{name}:{match[0]}" if len(match) == 1 else "unmapped:" + key
    require(
        targets.keys() == {s for row in original.values() for s in row["checks"]}, "Changed delta locations"
    )
    require(len(set(targets.values())) == len(targets), "Ambiguous delta relocation")
    return {key: dict(checks=[targets[s] for s in row["checks"]]) for key, row in original.items()}


def references(rows):
    wanted = {
        vid for row in rows for vid, (kind, _) in row["baseline"]["references"].items() if kind == "断言"
    }
    runtime = list(read("evidence/runtime/web.jsonl"))
    refs = index(r for r in runtime if r.get("id") in wanted)
    anchors = index(r for r in read("evidence/runtime/anchors.jsonl") if r.get("id") in wanted)
    require(refs.keys() == anchors.keys() == wanted, "Missing original assertion locations")
    by_file = defaultdict(dict)
    for vid, ref in refs.items():
        path = ref["source"].rsplit(":", 1)[0]
        by_file[path][vid] = (
            anchors[vid],
            {line for _, locations in ref["runs"].values() for line, _ in locations},
        )
    return runtime[0]["base"], by_file


def matches(run, meta, counts, reference, same, found, replacements):
    """Use the FE11 relocation and full-call identity rules only on observed candidate files."""
    base, by_file = reference
    reviewed = CURRENT | branch_replacements(run)
    for path in sorted({site.rsplit(":", 1)[0] for site in counts} & by_file.keys()):
        history = path.startswith(HISTORY)
        if history != (meta["suite"] == "history"):
            continue
        f = run / "tests" / path.removeprefix(HISTORY) if history else run / "run" / path
        lines = f.read_text().splitlines()
        positions = relocation(run, path, base)
        for vid, (anchor, old_lines) in by_file[path].items():
            if vid in UPDATED:
                revised = [n for n, line in enumerate(lines, 1) if line.strip() == UPDATED[vid]]
                if len(revised) == 1:
                    location = f"{path}:{revised[0]}"
                    if counts[location]:
                        found[vid].add((run.name, location))
                        replacements.add(vid)
                    continue
            if vid in reviewed:
                checks = reviewed[vid]
                if all(
                    n <= len(lines)
                    and strip_probe(path, n, lines[n - 1]).strip() == expression
                    and counts[f"{path}:{n}"]
                    for n, expression in checks.items()
                ):
                    found[vid].update((run.name, f"{path}:{n}") for n in checks)
                    replacements.add(vid)
                continue
            for line in old_lines:
                old = source_line(anchor, line)
                n = positions.get(old)
                if n and counts[f"{path}:{n}"] and same(run, path, old, n):
                    found[vid].add((run.name, f"{path}:{n}"))
    relocation.cache_clear()


def proof(rows, samples, same, reference, delta, sites, changed):
    # run/frontend in each lab, never this checkout's frontend, is authoritative for the delta.
    found, cases, extra = defaultdict(set), defaultdict(set), defaultdict(set)
    replacements = set(CURRENT)
    for run, (meta, counts, run_cases, run_extra) in samples.items():
        for key, locations in run_cases.items():
            cases[key].update(locations)
        for key, locations in run_extra.items():
            extra[key].update(locations)
        for key, record in delta.items():
            for location in record["checks"]:
                if counts[location]:
                    extra[key].add((run.name, location))
        matches(run, meta, counts, reference, same, found, replacements)
    require((cases.keys() | extra.keys()) <= {row["id"] for row in rows}, "Inactive observed interaction")
    return index(bases(rows, found, replacements, cases, extra, delta, sites, changed))


def observed_http(run, contracts):
    """Keep recognized route templates only. Event transport does not identify a specific event."""
    path = run / "observed.txt"
    if not path.is_file():
        return {}
    names = set(path.read_text().splitlines())
    return {
        k: sorted(names.intersection(routes))
        for k, routes in contracts.items()
        if k.startswith("H") and names.intersection(routes)
    }


def exclusive_routes(rows, contracts):
    # A shared API may be read as part of bootstrap by hundreds of unrelated tests.
    owners = Counter(k for row in rows for k in row["transport"])
    frequencies = Counter(route for routes in contracts.values() for route in routes)
    return {
        k for k, routes in contracts.items() if owners[k] == 1 and all(frequencies[r] == 1 for r in routes)
    }


def classify(row, eligible, raw, endpoints):
    key = row["id"]
    chosen = eligible[key]
    related = {}
    for check, observations in raw[key]["hits"].items():
        other = set(observations) - set(chosen["hits"].get(check, ()))
        if other:
            related[check] = sorted(other)
    result = {k: v for k, v in chosen.items() if v}
    if related:
        result["ineligibleHits"] = related
    if chosen["direct"]:
        result["level"] = "直接"
    elif chosen["hits"] or related:
        result["level"] = "间接"
    else:
        linked = {k: sorted(endpoints[k]) for k in row["transport"] if k in endpoints}
        result["level"] = "触发" if linked else "未测"
        if linked:
            result["transportOnly"] = linked
    return result


def run_directories(lab, names=None, manifest=None):
    """Resolve only runs inside the chosen candidate, including names printed by run_browser.py."""
    local = lab / ".local"
    require(names is None or manifest is None, "Use one batch selector")
    if manifest is not None:
        names = [line.strip() for line in manifest.read_text().splitlines() if line.strip()]
    if names is None:
        names = [p.name for p in local.glob("fe-*") if p.is_dir()]
    selected = set()
    for value in names:
        path = Path(value)
        require(".." not in path.parts, "Invalid run directory")
        if path.parent == Path("."):
            path = local / path
        elif path.parent == Path(".local"):
            path = lab / path
        elif not path.is_absolute():
            path = ROOT / path
        require(
            path.parent == local
            and not path.is_symlink()
            and path.resolve() == path
            and path.is_dir()
            and path.name.startswith("fe-"),
            "Run directory must belong to this lab",
        )
        require(path not in selected, "Duplicate run directory")
        selected.add(path)
    require(selected, "Empty browser batch")
    return sorted(selected)


def reconcile(lab, replay=(), names=None, manifest=None):
    require(lab.is_relative_to(ROOT / ".local") and lab == lab.resolve(), "Use a verified FE13 lab")
    source = verify(lab)
    rows = ledger(lab)
    validate(rows)
    book = lab / "docs/product-inventory"
    require(inventory_commit(book) == source["backend"], "Wrong lab inventory")
    live = index(
        row
        for p in sorted((book / "interactions").glob("*.jsonl"))
        for row in map(json.loads, p.read_bytes().splitlines())
    )
    retired = {k: r["successors"] for k, r in live.items() if r.get("life") == "已替换"}
    active = index(rows)
    require(
        len(retired) == 6
        and live.keys() - retired.keys() == active.keys()
        and all(v and set(v) <= active.keys() for v in retired.values()),
        "Review active W list",
    )
    sites = reviewed_sites()
    changed = coverage_changes(book)
    delta = delta_sites(lab / "frontend")
    reference = references(rows)
    contracts = {
        o["id"]: o["transport"]
        for o in map(json.loads, (book / "contracts/web.jsonl").read_bytes().splitlines())
    }
    exclusive = exclusive_routes((live[k] for k in active), contracts)
    runs, samples = {}, {}
    local = lab / ".local"
    batch = run_directories(lab, names, manifest)
    for run in batch:
        info, sample = inspect_run(lab, run, rows, source)
        info["http"] = observed_http(run, contracts)
        if info["state"] != "complete":
            argv = [
                ".venv/bin/python",
                "-B",
                "scripts/frontend_acceptance/fe13_lab.py",
                "--lab",
                lab.relative_to(ROOT).as_posix(),
                *info["args"],
            ]
            info["retryCommand"] = "PLAYWRIGHT_BROWSER=" + info["engine"] + " " + shlex.join(argv)
        runs[run.name] = info
        if sample[1] and "diagnostic" not in info:
            samples[run] = sample
    require(
        runs and len({m["sha256"] for m in runs.values()}) == len(runs),
        "No browser runs or duplicate manifest",
    )
    link_replays(runs, [[run_directories(lab, [v])[0].name for v in pair] for pair in replay])
    same, ambiguous = validated_calls(lab / "frontend", samples)
    for name, locations in ambiguous.items():
        runs[name]["ambiguous"] = sorted(locations)
    output = {}
    summary = {}
    for engine, subset in by_scope(samples, runs).items():
        valid = {run: s for run, s in subset.items() if runs[run.name]["eligible"]}
        incomplete = {run: s for run, s in subset.items() if not runs[run.name]["eligible"]}
        evidence = proof(rows, valid, same, reference, delta, sites, changed)
        raw = proof(rows, incomplete, same, reference, delta, sites, changed) if incomplete else evidence
        endpoints = defaultdict(set)
        for name, info in runs.items():
            if info["engine"] == engine and "diagnostic" not in info:
                for key in info["http"].keys() & exclusive:
                    endpoints[key].add(name)
        output[engine] = [classify(live[row["id"]], evidence, raw, endpoints) for row in rows]
        counts = Counter(r["level"] for r in output[engine])
        summary[engine] = {name: counts[name] for name in ("直接", "间接", "触发", "未测")}
    require(verify(lab) == source, "Candidate changed during audit")
    for name, info in runs.items():
        path = local / name
        require(
            sha256((path / "run.json").read_bytes()).hexdigest() == info["sha256"]
            and log_digests(path) == info["logs"],
            "Raw evidence changed during audit",
        )
    return dict(
        lab=lab.relative_to(ROOT).as_posix(),
        selected=names is not None or manifest is not None,
        source=source,
        retired=retired,
        summary=summary,
        runs=runs,
        paths={
            "frontend/tests/": "run/frontend/tests/",
            "docs/web-feature-inventory/tests/": "tests/",
            "scripts/frontend_acceptance/": "tools/",
        },
    ), output


def compact(report):
    """Do not publish local paths, original titles, command filters, or exception text."""
    fields = (
        "suite",
        "engine",
        "node",
        "state",
        "eligible",
        "diagnostic",
        "filtered",
        "exitCode",
        "inputSha256",
        "titlesSha256",
        "totals",
        "observedLines",
        "assertionLines",
    )
    records = {}
    for info in report["runs"].values():
        item = {k: info[k] for k in fields if k in info}
        if "replayOf" in info:
            item["replayOf"] = report["runs"][info["replayOf"]]["sha256"]
        if info.get("exceptions"):
            item["exceptions"] = [[v["no"], v["status"], v["outputLine"]] for v in info["exceptions"]]
        records[info["sha256"]] = item
    return {k: report[k] for k in ("source", "summary", "selected", "sha256")} | {"runs": records}


def publish(out, report, evidence, include_compact=False):
    require(out.is_relative_to(ROOT / ".local") and not out.exists(), "Use a new private audit directory")
    out.mkdir(parents=True, mode=0o700)
    for engine, rows in evidence.items():
        data = b"".join(encoded(row) for row in rows)
        (out / f"{engine}.jsonl").write_bytes(data)
        report.setdefault("sha256", {})[engine] = sha256(data).hexdigest()
    if include_compact:
        (out / "compact.json").write_bytes(encoded(compact(report)))
    (out / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    batch = parser.add_mutually_exclusive_group()
    batch.add_argument(
        "--run", action="append", help="A run name, .local/fe-* entry or directory. Repeat for a batch."
    )
    batch.add_argument("--manifest", type=Path, help="One run name or path per line.")
    parser.add_argument("--compact", action="store_true", help="Also write path-free compact.json.")
    parser.add_argument(
        "--replay",
        action="append",
        nargs=2,
        metavar=("PARENT", "RERUN"),
        default=[],
        help="Join a failed or skipped original with its same-input rerun. Both runs remain visible.",
    )
    args = parser.parse_args()
    lab = args.lab.resolve()
    report, evidence = reconcile(lab, args.replay, args.run, args.manifest)
    publish(args.out.resolve(), report, evidence, args.compact)
    print(json.dumps(dict(runs=len(report["runs"]), summary=report["summary"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
