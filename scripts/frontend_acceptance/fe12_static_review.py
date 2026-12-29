"""Reconcile focused FE12 observations with the original 117 IDs. Never rewrite FE11."""

import argparse
from collections import Counter, defaultdict
import csv
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from fe11_baseline import lines, tree
from fe11_browser import green_tap, verify_commit
from fe11_non_tap import archive
from fe11_snapshot import CURRENT, LIVE, inventory_digest
from fe12_static_probe import configure, measured, JOBS, ENGINES
from fe12_triage import frozen
from matrix import BOOK, HISTORY, ROOT, index, require
from run_browser import digest

COMMIT = "18cf4a091b7aa601aad2a08fa34fdb489743e0d1"
TABLE = Path(__file__).with_name("fe12_static.tsv")
COUNT = dict(
    click=9, plan=1, drag=2, menu=2, revision=1, nav=12, early=6, proof=4, prefs=5, search=2, order=2, sort=2
)
LEGACY = dict(
    legacy="scripts/frontend_acceptance/fe12_static_legacy.py",
    personal="tests/test_personal_sync.py",
    accounts="tests/test_web_accounts.py",
)
R51 = {"W09-122", "W09-123", "W09-124", "W09-125", "W09-251"}


def location(name):
    if name in LEGACY:
        return LEGACY[name]
    file = JOBS[name][0]
    return file if file.endswith(".mjs") else HISTORY + file + ".test.mjs"


@cache
def recipe(engine):
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        header = configure(engine, temp)
        return header, measured(temp)


def match_locators(refs, commit):
    for ref in refs.split(","):
        file, number = ref.split(":")
        interval = list(map(int, number.split("-")))
        require(0 < interval[0] <= interval[-1] <= len(lines(tree(commit)[file])), "Invalid source: " + ref)


def approved(labs):
    seen = defaultdict(dict)
    runs = {}
    for lab in labs:
        doc = json.loads((lab / "probe.json").read_bytes())
        engine = doc["engine"]
        require(engine in ENGINES, "Unexpected engine")
        header, files = recipe(engine)
        require(all(doc.pop(k) == value for k, value in header.items()), "Unmatched build")
        require(measured(lab) == files, "Changed observer or application")
        for group, meta in doc.items():
            folder = lab / group
            require(group in JOBS and group not in seen[engine], "Unexpected or duplicate group")
            require(meta["code"] == 0 and digest(folder) == meta["hash"], "Red or changed group: " + group)
            require(green_tap((folder / "tap").read_text()) == COUNT[group], "Incomplete group: " + group)
            counts = Counter()
            for row in map(json.loads, (folder / "assertions.jsonl").read_bytes().splitlines()):
                require(all(type(c) is int and c > 0 for c in row.values()), "Invalid count")
                counts.update(row)
            branches = defaultdict(list)
            for name in ("cases", "conditions"):
                path = folder / (name + ".jsonl")
                if path.exists():
                    for row in map(json.loads, path.read_bytes().splitlines()):
                        group_file = row.get("group")
                        source = (
                            ("case_groups/" + group_file if group_file else "case-probes")
                            if name == "cases"
                            else "condition-probes"
                        )
                        branches[row["id"]].append(f"scripts/frontend_acceptance/{source}.mjs:{row['line']}")
            seen[engine][group] = counts, branches
            runs[f"{engine}/{group}"] = meta["hash"]
    return seen, runs


def collect(key, spec, counts, branches):
    base, _, case = spec.partition("@")
    name, codes = base.split(":")
    checks = []
    for item in codes.split(","):
        line, _, times = item.partition("x")
        site = f"{location(name)}:{line}"
        require(
            counts[site] == int(times or "1"), f"Unobserved or ambiguous: {key} {site} got {counts[site]}"
        )
        checks.append(site)
    if case:
        site, hits = case.rsplit("x", 1)
        file, line = site.rsplit(":", 1)
        path = f"scripts/frontend_acceptance/{file}.mjs:{line}"
        require(branches.get(key) == [path] * int(hits), "Unexpected branch " + key)

        checks.extend(branches[key])
    return sorted(set(checks))


def review(labs, legacy, partial=False):
    require(inventory_digest(BOOK) == LIVE, "Review inventory")
    verify_commit(ROOT / "frontend", COMMIT)
    for path, data in archive(
        COMMIT, "backend", "tests", "scripts/frontend_acceptance", "docs/web-feature-inventory"
    ).items():
        require((ROOT / path).read_bytes() == data, "Frozen input changed: " + path)
    require(
        digest(ROOT / "frontend/dist") == "c9427e32fdbdaaab9ab768354059f0956e643d7dceb048f08c3428eb2f4588ff",
        "Different build",
    )

    features = index(map(json.loads, (BOOK / "mappings/interaction-feature.jsonl").read_bytes().splitlines()))
    items = index(
        json.loads(line)
        for f in sorted((BOOK / "interactions").glob("*.jsonl"))
        for line in f.read_bytes().splitlines()
    )
    require(
        sha256(TABLE.read_bytes()).hexdigest()
        == "e870f1de66c339acdae79e4b4cf10ff9b906cacc24e981af0558d6691f862425",
        "Review changed observations",
    )
    original = {x["id"] for x in frozen("frontend-fe11-results") if x.get("status") == "仅静态核对"}
    expected = index(
        dict(id=k, main=m, source=s, requirements=r, observation=a, boundary="" if b == "-" else b)
        for k, m, s, r, a, b in csv.reader(TABLE.read_text().splitlines(), delimiter="\t")
    )
    require(len(original) == 117 and set(expected) == original, "Unexpected static IDs")
    seen, runs = approved(labs)
    if not partial:
        require(all(set(seen[e]) == set(JOBS) for e in ENGINES), "Missing browser group")
    require(
        sha256(legacy.read_bytes()).hexdigest()
        == "4d8a0ba5522ab95fcd7bf29b9ddfaeb24fbc9d88258930ae72219236e36e9870",
        "Incomplete Python run",
    )
    legacy_hits = json.loads(legacy.read_bytes())
    runs["python"] = sha256(legacy.read_bytes()).hexdigest()
    rows = []
    for key, row in sorted(expected.items()):
        d = items[key]
        match_locators(row["main"], CURRENT)
        match_locators(row["source"], COMMIT)
        hits = {}
        groups = row["requirements"].split()
        backend = key.startswith("W24-")
        for spec in groups:
            name = spec.split(":")[0]
            if backend:
                hits["python/" + name] = collect(key, spec, legacy_hits, {})
                continue
            for engine in ENGINES:
                if name in seen[engine]:
                    hits[f"{engine}/{name}"] = collect(key, spec, *seen[engine][name])
        complete = not backend and len(hits) == len(groups) * len(ENGINES)
        boundary = row["boundary"]
        passed = complete and key not in R51 and not boundary and not d["transport"]
        status = "已验证通过" if passed else "部分验证" if hits else "仅静态核对"
        rows.append(
            dict(
                id=key,
                commit=COMMIT,
                status=status,
                checks=sorted({c for entries in hits.values() for c in entries}),
                main=row["main"].split(","),
                source=row["source"].split(","),
                features=features[key]["features"],
                trigger=d["trigger"],
                expected=d["result"],
                observation=row["observation"],
                requirements=row["requirements"],
                observed=sorted(hits),
                transport=d["transport"],
                boundary=boundary,
            )
        )
    header = dict(
        record="FE12.1",
        commit=COMMIT,
        main=CURRENT,
        summary=dict(Counter(x["status"] for x in rows)),
        assets=digest(ROOT / "frontend/dist"),
        scope="隔离合成数据。浏览器为桌面或模拟触屏，非实机。具传输依赖者均未在此核双后端。W09-122..125/251 单列 R51。",
        inputs={
            path.name: sha256(path.read_bytes()).hexdigest()
            for path in [TABLE, *sorted(TABLE.parent.glob("fe12_static_*.py"))]
        },
        runs=dict(sorted(runs.items())),
    )
    return header, rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("labs", type=Path, nargs="+")
    parser.add_argument("--legacy", type=Path, required=True)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    header, rows = review(args.labs, args.legacy, args.partial)
    for entry in (header, *rows):
        print(json.dumps(entry, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
