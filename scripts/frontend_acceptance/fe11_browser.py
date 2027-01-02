"""Reconcile green browser labs by engine. Output observations only, never W verdicts."""

import argparse
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from case_assertions import add_cases, groups
from condition_assertions import apply_conditions
from fe11_current import changes
from fe11_non_tap import archive, completion, driver_source
from fe11_history_replay import original, tap, verify_files
from fe11_supported import KIND as SUPPORTED, verify as verify_supported
from fe11_snapshot import ARCHIVES, CURRENT, LIVE, archive_digest, inventory_digest, digest as bundle, tables
from hits import collect, read_run, BRANCH_TESTS, original as baseline
from ledger_sources import check_call
from matrix import BOOK, HISTORY, ROOT, index, matrix, require, validate, read
from run_browser import digest, prepare

HERE = Path(__file__).parent
HELPERS = "73a724227920b51ff7eb5a1acd7b5e2e46f668da78729e94ae2642cb8f3eebe5"
# Old Shift movement requirements conflict with the new resize interaction.
CONFLICT = {f"W19-{n}" for n in (491, 495, 499, 503)}


def reviewed_sites():
    """Bind computed probe IDs to observed call sites from FE1–9 and FE10.1."""
    require(archive_digest(ROOT / "docs") == ARCHIVES, "Changed historical archives")
    helpers = [HERE / name for name in ("case-probes.mjs", "condition-probes.mjs")]
    helpers.extend((HERE / "case_groups").glob("*.mjs"))
    fingerprint = bundle((p.relative_to(HERE).as_posix(), p.read_bytes()) for p in sorted(helpers))
    # This also pins the W22-149 route correction from /state to /status.
    require(fingerprint == HELPERS, "Review changed result probes")
    expected = defaultdict(set)
    sources = {}

    def bind(key, path, n):
        # catalog_scope gained the zero-write checks, receipt_reconcile an import.
        if path == "scripts/frontend_acceptance/case_groups/catalog_scope.mjs":
            n = {31: 36, 41: 51, 45: 55, 48: 58, 98: 108}.get(n, n)
        if path == "scripts/frontend_acceptance/case_groups/receipt_reconcile.mjs" and 121 <= n <= 128:
            n += 1
        # The dock's listener instrumentation moved below the assertions.
        if path == "scripts/frontend_acceptance/case_groups/interaction_layout.mjs" and n > 184:
            n -= 18 if n < 290 else 17
        if path not in sources:
            sources[path] = (ROOT / path).read_text().splitlines()
        check_call(key, path, sources[path], n)
        expected[key].add(f"{path}:{n}")

    for number in range(1, 10):
        file = ROOT / f"docs/progress/frontend-fe{number}.jsonl"
        for row in map(json.loads, file.read_bytes().splitlines()):
            if row["record"] == "interaction":
                for kind in ("case", "result"):
                    for files in row["checks"].get(kind, {}).values():
                        for path, lines in files.items():
                            for n in lines:
                                bind(row["id"], path, n)
    file = ROOT / "docs/progress/frontend-fe10-1.jsonl"
    for row in map(json.loads, file.read_bytes().splitlines()):
        if row["record"] == "probe":
            for refs in row.get("checks", {}).values():
                for ref in refs:
                    path, line = ref.rsplit(":", 1)
                    bind(row["id"], path, int(line))
    # Verify both the background timer and the two actual transcript reads.
    bind("W12-243", "scripts/frontend_acceptance/case_groups/timeline_sync.mjs", 61)
    require(len(expected) == 4956 and sum(map(len, expected.values())) == 5316, "Review W probes")
    require(all(keys <= expected.keys() for _, keys in groups().values()), "New case ID")
    return expected


def verify_commit(frontend, commit):
    expected = {k.removeprefix("frontend/"): v for k, v in archive(commit, "frontend").items()}
    actual = {
        path.relative_to(frontend).as_posix(): path.read_bytes()
        for path in frontend.rglob("*")
        if path.is_file() and path.relative_to(frontend).parts[0] not in {"dist", "node_modules", ".vite"}
    }
    require(expected == actual, "Frontend differs from commit")


def archived_cases(frontend):
    """Select a historical recipe only for a verified FE13 input with that exact generator."""
    lab = frontend.parent
    if not (lab / "fe13-source.json").is_file():
        return None
    generator = lab / "scripts/frontend_acceptance/case_assertions.py"
    content = generator.read_bytes()
    revision = {
        "ad023169e41882cff17ff26f4a0996aefd9a428eefb97cf6a80064f5517bbdb0": "sync",
        "bf46861e43520e46fe9b8a7abb5a8a9d6ee6122c225a6643663c49f2c687abb9": "missing-read",
    }.get(sha256(content).hexdigest())
    if revision:
        return revision
    require(content == (HERE / "case_assertions.py").read_bytes(), "Review historical case generator")
    return None


@cache
def recipe(frontend, conditions, cases, engine):
    """Reconstruct the actual runner transformations in a fresh private copy."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        previous = os.environ.get("PLAYWRIGHT_BROWSER")
        os.environ["PLAYWRIGHT_BROWSER"] = engine
        try:
            stamp, changes = prepare(root, frontend)
        finally:
            if previous is None:
                del os.environ["PLAYWRIGHT_BROWSER"]
            else:
                os.environ["PLAYWRIGHT_BROWSER"] = previous
        probes = apply_conditions(root / "tests") if conditions else {}
        details = add_cases(root / "tests", archived=archived_cases(frontend)) if cases else {}
        observer = root / "tools/observe.mjs"
        observer.write_text(
            observer.read_text().replace("process.env.NODE_V8_COVERAGE", "process.env.RC_ASSERT_DIR")
        )
        shutil.copyfile(HERE / "observe-async.mjs", root / "tools/observe-async.mjs")
        return {
            "snapshot": stamp,
            "adaptations": changes,
            "cases": details,
            "probes": probes,
            "tools": digest(root / "tools"),
            "tests": digest(root / "tests"),
            "frontend": digest(root / "run/frontend"),
        }


def green_tap(text):
    titles = re.findall(r"^# Subtest: (.*)$", text, re.M)
    outcomes = re.findall(r"^ok (\d+) - (.*)$", text, re.M)
    require(
        titles and outcomes == [(str(i), title) for i, title in enumerate(titles, 1)], "Incomplete TAP titles"
    )
    require(
        not re.search(r"^\s*(?:not ok |Bail out!|ok .*# (?:SKIP|TODO))", text, re.M | re.I),
        "Failed or skipped test",
    )
    n = len(titles)
    summary = f"1..{n}\n# tests {n}\n# suites 0\n# pass {n}\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
    require(
        text.count("TAP version 13") == text.count("\n# tests ") == 1 and summary in text, "Non-green TAP"
    )
    return n


def replay(parent, lab):
    # The original failures remain. Only a complete, named replay can contribute.
    require(not (lab / "run.json").exists(), "Mixed replay and full run")
    partial = json.loads((lab / "partial.json").read_bytes())
    if partial.get("kind") == SUPPORTED:
        return verify_supported(parent, lab)
    meta, selection = original(parent)
    require(partial == {**selection, "logs": verify_files(lab, meta)}, "Changed partial manifest")
    require(selection["original"] == digest(lab / "original"), "Changed replay input")
    require(tap((lab / "output.log").read_text(), {}) == selection["selected"], "Changed selection")
    return meta, partial


@cache
def git_tree(commit):
    files = subprocess.check_output(
        ["git", "ls-tree", "-r", "--full-tree", "--name-only", commit], cwd=ROOT, text=True
    )
    return set(files.splitlines())


def parsed(frontend, files):
    data = subprocess.check_output(
        ["node", str(HERE / "fe11_assertions.cjs")],
        cwd=frontend,
        input=json.dumps(list(files.values()), ensure_ascii=False).encode(),
    )
    return dict(zip(files, json.loads(data), strict=True))


def validated_calls(frontend, samples):
    """Observe all successful calls, then compare the whole assertion with its archived body."""
    texts, observed = {}, {}
    for lab, (_, counts) in samples.items():
        require(counts, "Missing assertion counters")
        for ref, count in counts.items():
            match = re.fullmatch(
                r"((?:frontend/tests/|docs/web-feature-inventory/tests/)[\w./-]+\.mjs):([1-9]\d*)", ref
            )
            require(match and type(count) is int and count > 0, "Invalid observed assertion")
            path = match[1]
            require(".." not in Path(path).parts, "Invalid source")
            if (lab, path) not in observed:
                copy = (
                    lab / "tests" / path.removeprefix(HISTORY)
                    if path.startswith(HISTORY)
                    else lab / "run" / path
                )
                text = copy.read_text()
                stamp = sha256(text.encode()).hexdigest()
                texts[stamp] = text
                observed[lab, path] = stamp
    current = parsed(frontend, texts)
    ambiguous = defaultdict(list)
    for lab, (_, counts) in samples.items():
        for ref in list(counts):
            path, n = ref.rsplit(":", 1)
            statements = current[observed[lab, path]]
            require(n in statements, "No assertion at " + ref)
            if not statements[n]:
                ambiguous[lab.name].append(ref)
                del counts[ref]
    base = next(read("evidence/runtime/web.jsonl"))["base"]
    archived = {}
    for _, path in observed:
        if path in archived:
            continue
        revision = BRANCH_TESTS if path.startswith(HISTORY) else base
        if path in git_tree(revision):
            archived[path] = "\n".join(baseline(revision, path))
    previous = parsed(frontend, archived)

    def same(lab, path, old, new):
        signature = previous.get(path, {}).get(str(old))
        return signature and signature == current[observed[lab, path]].get(str(new))

    return same, ambiguous


# Ordered output from the supported script-only suites, independent of browser name.
MARKERS = {
    "browser": "0903c740899199588def3af6e3ac6b97da92f6d0a899bfe609e784797882bc93",
    "auth-baseline": "bbc3890f30a42ad52ff0a95e0d30da389b73db646c237dc0e17c1c8e9779e529",
    "landscape": "4f25b9584148d87e37bb51f91aa0c180a783271b8508842d41868e527d7bd301",
}


def completed(meta, lab):
    text = (lab / "output.log").read_text()
    if meta["suite"] in {"login", "receipts", "timeline"}:
        return completion(meta, lab, text)
    if "TAP version 13" in text:
        return {"tests": green_tap(text)}
    # These four npm scripts do not use node:test. Require every completion marker.
    suite, engine = meta["suite"], meta["engine"]
    require(
        f" test:{suite}\n" in text and not re.search(r"^(?:not ok|SKIP|FAIL|Bail out!)", text, re.M),
        "Unknown runner",
    )
    if suite == "accessibility":
        names = "keyboardChoices spaceChoices panelApprovalFocus panelSummaryFocus terminalAndStatus historySearch delayedSettings unavailableHistorySearch narrowScan".split()
        require(re.findall(r"^Verified (\w+)$", text, re.M) == names, "Incomplete accessibility")
    else:
        names = re.findall(r"^PASS (.*)$", text, re.M)
        normalized = [re.sub(engine + r"(?=\)?$)", "{engine}", n) for n in names]
        require(sha256("\n".join(normalized).encode()).hexdigest() == MARKERS.get(suite), "Incomplete script")
    return {"markers": len(names)}


def check_selection(meta, lab, counts):
    names = meta["files"]
    require(len(names) == len(set(names)), "Repeated test file")
    if meta["suite"] == "history":
        require(names and meta["cases"] and meta["probes"], "History needs --cases --conditions")
        selected = set(names)
        require(
            all(re.fullmatch(r"[\w/-]+\.test\.mjs", p) and (lab / "tests" / p).is_file() for p in names),
            "Unknown history file",
        )
        for site in counts:
            path = site.rsplit(":", 1)[0]
            if path.startswith(HISTORY) and path.endswith(".test.mjs"):
                require(path.removeprefix(HISTORY) in selected, "Unselected history assertion")
        cases = lab / "cases.jsonl"
        if cases.exists():
            observed = {json.loads(line).get("group", "") for line in cases.read_bytes().splitlines()}
            for group in observed:
                require(
                    group in groups() and any(name + ".test.mjs" in selected for name in groups()[group][0]),
                    "Unselected case group",
                )
    else:
        require(not meta["cases"], "Case probes outside history")
        if names:
            registry = (lab / "run/frontend/tests/workspace-domains.mjs").read_text()
            require(
                meta["suite"] == "workspace" and all(f"import './{name}'" in registry for name in names),
                "Wrong workspace selection",
            )


def observe(frontend, lab, parent=None):
    if parent:
        meta, stored = replay(parent, lab)
        counts = Counter()
        for line in (lab / "assertions.jsonl").read_bytes().splitlines():
            counts.update(json.loads(line))
        raw = lab / "partial.json"
    else:
        meta, counts = read_run(lab)
        require(not (lab / "partial.json").exists(), "Mixed partial and full run")
        stored, raw = meta, lab / "run.json"
    require(
        meta["engine"] in {"chromium", "firefox", "webkit"} and not meta["engineOverride"], "Unknown engine"
    )
    check_selection(meta, lab, counts)
    require(not meta.get("originalReviews"), "Original expectations are diagnostic only")
    require((lab / "snapshot").read_text() == meta["snapshot"], "Changed stamp")
    for key, value in recipe(frontend, bool(meta["probes"]), bool(meta["cases"]), meta["engine"]).items():
        require(value == meta[key], f"Unreviewed {key} in {lab.name}")
    outcome = completed(meta, lab)
    receipt = sha256(raw.read_bytes()).hexdigest()
    info = dict(
        record="suite",
        id=receipt[:16],
        suite=meta["suite"],
        engine=meta["engine"],
        sha256=receipt,
        node=meta["node"],
        **outcome,
        assertionLines=len(counts),
        logs=stored["logs"],
    )
    if parent:
        info["partialOf"] = stored["parent"]
        info["excluded"] = stored["excluded"]
    return info, (meta, counts)


# The same bootstrap, focus or mock request can occur during unrelated tests.
# These checks may support ID-specific results but never establish one by themselves.
SUPPORT_SOURCES = {
    HISTORY + "harness.mjs",
    "frontend/tests/fixture-browser.mjs",
    "frontend/tests/workspace/login.mjs",
    "frontend/tests/workspace/fixture.mjs",
}


def bases(rows, found, replacements, cases, extra, delta, sites, changed):
    references = {
        r["id"]: [v for v, (kind, _) in r["baseline"]["references"].items() if kind == "断言"] for r in rows
    }
    owners = defaultdict(set)
    for key, refs in references.items():
        for v in refs:
            for _, site in found.get(v, ()):
                owners[site].add(key)
    for key, refs in references.items():
        details = cases.get(key, set())
        other = extra.get(key, set())
        hits = {
            ("replacement:" if v in replacements else "") + v: sorted(found[v]) for v in refs if v in found
        }
        if details:
            hits["case"] = sorted(details)
        if other:
            hits["delta" if key in delta else "result"] = sorted(other)
        probes = {p for _, p in details | (set() if key in delta else other)}
        require(probes <= sites.get(key, set()), f"Unregistered result line {key}")
        missing = sorted(set(refs) - found.keys())
        missing_cases = sorted(sites.get(key, set()) - probes)
        missing_delta = sorted(set(delta.get(key, {}).get("checks", ())) - {p for _, p in other})
        review = []
        if key in changed:
            review.append("changed")
        if key in CONFLICT:
            review.append("conflict")
        if missing or missing_cases or missing_delta:
            review.append("incomplete")
        support = [
            name
            for name, locations in hits.items()
            if any(site.rsplit(":", 1)[0] in SUPPORT_SOURCES for _, site in locations)
        ]
        direct = []
        if not review:
            direct = [kind for kind in ("case", "result", "delta") if kind in hits and kind not in support]
            if not direct:
                direct = [
                    name
                    for name, locations in hits.items()
                    if name not in support and all(owners[site] == {key} for _, site in locations)
                ]
            if not direct:
                review.append(
                    "support" if support and len(hits) == len(support) else "shared" if hits else "none"
                )
        yield dict(
            id=key,
            hits=hits,
            direct=direct,
            support=support,
            missing=missing,
            missingDelta=missing_delta,
            missingCases=missing_cases,
            review=review,
        )


def review(frontend, commit, labs, pairs, *, include_observations=False):
    require(inventory_digest(BOOK) == LIVE, "Review inventory")
    sites = reviewed_sites()
    changed = changes(BOOK, tables(BOOK))
    rows = matrix()
    validate(rows)
    active = index(rows)
    live = index(
        r
        for file in (BOOK / "interactions").glob("*.jsonl")
        for r in map(json.loads, file.read_bytes().splitlines())
    )
    retired = {k: r["successors"] for k, r in live.items() if r.get("life") == "已替换"}
    require(
        len(retired) == 6
        and live.keys() - retired.keys() == active.keys()
        and all(v and set(v) <= active.keys() for v in retired.values()),
        "Review successors",
    )
    verify_commit(frontend, commit)
    manifests = {}
    samples = {}
    runs = {}
    for parent, lab in [*((None, lab) for lab in labs), *pairs]:
        require(lab.name not in runs, "Duplicate lab name")
        info, sample = observe(frontend, lab, parent)
        if info["suite"] in {"login", "receipts"}:
            info["driver"] = driver_source(lab, commit, info["suite"])
        require(info["id"] not in manifests, "Duplicate evidence")
        manifests[info["id"]] = info
        runs[lab.name] = info["id"]
        samples[lab] = sample
    require(len({v["engine"] for v in manifests.values()}) == 1, "Separate browser engines")
    first = next(iter(samples.values()))[0]
    same, ambiguous = validated_calls(frontend, samples)
    if include_observations:
        for lab, (_, counts) in samples.items():
            manifests[runs[lab.name]]["observations"] = dict(sorted(counts.items()))
    for name, locations in ambiguous.items():
        manifests[runs[name]]["ambiguous"] = sorted(locations)
    found, replacements, cases, extra, delta, _ = collect(rows, list(samples), samples.__getitem__, same)
    require(cases.keys() <= active.keys() and extra.keys() <= active.keys(), "Inactive observed ID")
    output = index(bases(rows, found, replacements, cases, extra, delta, sites, changed))
    summary = Counter()
    for row in output.values():
        summary.update(["direct" if row["direct"] else row["review"][0]])
        row["hits"] = {k: sorted((runs[run], site) for run, site in hits) for k, hits in row["hits"].items()}
    header = dict(
        record="snapshot",
        commit=commit,
        inventory=CURRENT,
        engine=first["engine"],
        snapshot=first["snapshot"],
        source=first["source"],
        assets=first["assets"],
        summary=summary,
    )
    for k, entry in active.items():
        output[k].update(
            owner=entry["owner"], priority=entry["priority"], baselineScope=entry["baseline"]["scope"]
        )
    for k, successors in retired.items():
        output[k] = dict(id=k, successors=successors)
    return header, list(manifests.values()), [output[k] for k in sorted(output)]


def compact(rows):
    """Only directly observed locations. Full JSONL retains every review reason and historical hit."""
    paths = {}
    short = []
    for row in rows:
        if "successors" in row:
            short.append(row)
            continue
        checks = []
        for kind in row["direct"]:
            for run, site in row["hits"][kind]:
                path, n = site.rsplit(":", 1)
                checks.append([kind, run, paths.setdefault(path, len(paths)), int(n)])
        short.append(
            dict(id=row["id"], checks=checks) if checks else dict(id=row["id"], review=row["review"])
        )
    yield {"record": "paths", "paths": list(paths)}
    yield from short


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labs", nargs="*", type=Path)
    parser.add_argument(
        "--partial", nargs=2, metavar=("PARENT", "REPLAY"), action="append", type=Path, default=[]
    )
    parser.add_argument("--frontend", type=Path, default=ROOT / "frontend")
    parser.add_argument("--commit", required=True)
    parser.add_argument("--compact", action="store_true")
    parser.add_argument(
        "--observations",
        action="store_true",
        help="Include private, unambiguous counters for additional manual reviews",
    )
    args = parser.parse_args()
    header, runs, rows = review(
        args.frontend.resolve(), args.commit, args.labs, args.partial, include_observations=args.observations
    )
    for record in (header, *runs, *(compact(rows) if args.compact else rows)):
        print(json.dumps(record, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
