"""Keep same-batch direct checks, archived labels, failed inputs and indirect links separate."""

import argparse
from collections import Counter, defaultdict
import csv
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

from archive_results import FLAGS, KINDS, JOB, SHA
from batch import ROOT, BE, FE, git, read_pins, require
from candidate_series import CANDIDATES
from browser_matrix import read as browser_files, verdict
from coverage_index import table
from joint import BATCH as JOINT, SUITES
from paired import CASES, ENGINES
from rollup import identity
from rust_archive import FE10, FE10_FILES, MATRIX_007, WORKER_007
from scripts.build.common import digest
from verify_matrix import checked, expect

DEFINITIONS = {
    "features.tsv": "fb474d73be760f6fbe29aa63259659f224175d9ca4cffc63cf320094e1f597e3",
    "interactions.tsv": "fe9284c9cd9ed71c2515d37d01d9d62121938efc2c2d64dd4167d460c3064ea7",
    "units/python.tsv": "fb4f6a4fd59a62d25584f373f0011010b3415fe622f42e25f020249ca8284201",
}
OBSERVED = {"assertion", "native", "python-check"}
CONDITIONAL = FLAGS | {"negative-label"}
TAG = re.compile(r"([WF][0-9]{2}-[0-9]{3})(?:[.][A-Za-z0-9_.:-]+)?")
HISTORY = {"A": 2556, "B": 2556, "C": 2283, "D": 2283}
ORIGINAL = "82df2e9cf94b42e9a5402b0995879a91"
MATRICES = {
    ORIGINAL: "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156",
    JOINT: MATRIX_007,
    **dict(CANDIDATES.values()),
}
NUMBERS = {"001": ORIGINAL, "007": JOINT, **{n: batch for n, (batch, _) in CANDIDATES.items()}}
JOINT_SCOPE = "3a81e9c84a54a18e88d3b47ab62e1b22150c5c311ac9a5cde90ea6623cbc9f46"


def field(value):
    return [] if value == "—" else value.split("|")


def definitions(folder, include_units=True):
    data = []
    for filename, checksum in DEFINITIONS.items():
        if not include_units and filename == "units/python.tsv":
            data.append([])
            continue
        path = (folder / filename).absolute()
        require(
            path == path.resolve() and digest(path) == checksum,
            "Update product or test index before continuing",
        )
        with path.open() as f:
            data.append(list(csv.DictReader(f, delimiter="\t")))
    features, interactions, units = data
    current = {r["W"] for r in interactions if not field(r["替换终点"])}
    all_f = {r["F"] for r in features}
    require(len(current) == 7152 and len(interactions) == 7158 and len(all_f) == 1442, "Missing definition")
    require(all(set(field(r["替换终点"])) <= current for r in interactions), "Unknown replacement")
    require(all(set(field(r["生效W"])) <= current for r in features), "Unknown W")
    return features, interactions, units


def inputs_for(folder, pins):
    matrix = checked(folder / "matrix.json")
    require(
        digest(folder / "matrix.json") == MATRICES.get(matrix["batch"])
        and not (folder / "increment.json").exists()
        and pins == {k: v["commit"] for k, v in matrix["branches"].items()},
        "Wrong pinned sources or matrix",
    )
    if matrix["batch"] == ORIGINAL:
        return matrix, None
    # Reuse only the immutable ID mapping. The old development status columns
    # and Python test verdicts are not observations of the new batch.
    old = ROOT / "docs/acceptance/001"
    require(digest(old / "matrix.json") == MATRICES[ORIGINAL], "Changed reference matrix")
    reference = checked(old / "matrix.json")
    for directory, receipt in ((old, reference), (folder, matrix)):
        require(digest(directory / "versions.json") == receipt["versions"], "Wrong version manifest")
    inventory = checked(folder / "versions.json")["inventory"]
    require(
        inventory == checked(old / "versions.json")["inventory"]
        and inventory["commit"] == pins["main"] == reference["branches"]["main"]["commit"],
        "The product inventory changed",
    )
    return matrix, dict(
        number="001", batch=ORIGINAL, inventory=inventory, fields=["F", "生效W", "主责操作", "W", "替换终点"]
    )


@cache
def archived_jobs(commit):
    """Recover the exact allowed task identities from the unchanged FE10 selection."""
    names = {"python": set(), "rust": set()}
    hashes = []
    for part in FE10_FILES:
        path = f"frontend-fe10-{part}.jsonl"
        raw = git(ROOT, "show", f"{commit}:docs/progress/{path}")
        hashes.append((path, sha256(raw).hexdigest()))
        for item in map(json.loads, raw.splitlines()):
            if item["record"] == "pair":
                for variant in item["variants"]:
                    names[item["backend"]].update(item["id"] + "-" + e for e in variant["engines"])
    require(
        sha256(json.dumps(hashes, separators=(",", ":")).encode()).hexdigest() == FE10
        and len(names["python"]) == HISTORY["A"]
        and len(names["rust"]) == HISTORY["C"],
        "Wrong FE10 source",
    )
    return names


def history(entries, meta, identifiers, group):
    by_job = defaultdict(list)
    runs = meta["runs"]
    active = 0
    position = errors = 0
    for pointer, r in enumerate(entries, 1):
        require(
            type(r["run"]) is int and type(r["line"]) is int and 1 <= r["run"] <= len(runs),
            "Wrong archive run",
        )
        if r["run"] != active:
            if active:
                expect(runs[active - 1], run=active, received=position, failures=errors)
            require(r["run"] == active + 1, "Non-contiguous archive")
            active += 1
            position = errors = 0
        position += 1
        name = r["job"]
        status = r["status"]
        require(
            JOB.fullmatch(name)
            and r["engine"] in ENGINES
            and name.endswith("-" + r["engine"])
            and r["line"] == position,
            "Wrong job identity",
        )
        require(all(SHA.fullmatch(r[k]) for k in ("logSha256", "rawSha256")), "Missing observation digest")
        series = by_job[name]
        require(
            ((active == 1 or meta["partial"]) and not series)
            or (
                active > 1
                and series
                and series[-1][1]["status"] == "failed"
                and series[-1][1]["run"] < active
            ),
            "Unmatched or duplicate retry",
        )
        if status == "failed":
            errors += 1
            require(
                "labels" not in r and isinstance(r["affected"], list) and set(r["affected"]) <= identifiers,
                "Failure cannot prove a label",
            )
        else:
            require(
                status == "observed" and "affected" not in r and r.get("reason") is None and r["version"],
                "Unknown archive verdict",
            )
            block = r["labels"]
            require(
                set(block) <= KINDS | FLAGS
                and all(
                    isinstance(w, list) and w == sorted(set(w)) and set(w) <= identifiers
                    for w in block.values()
                ),
                "Unknown archive label",
            )
        series.append((pointer, r))
    require(active == len(runs) > 0, "Incomplete archive")
    expect(runs[-1], run=active, received=position, failures=errors)
    require(len(by_job) == meta["present"], "Missing observation")
    if not meta["partial"]:
        require(len(by_job) == runs[0]["received"] == HISTORY[group], "Incomplete production run")
    retry = []
    labels = defaultdict(set)
    for name, series in by_job.items():
        last = series[-1][1]
        if last["status"] == "failed":
            retry.append(name)
        else:
            for kind, values in last["labels"].items():
                labels[kind].update(values)
    expect(
        meta,
        first=dict(Counter(r[0][1]["status"] for r in by_job.values())),
        latest=dict(Counter(r[-1][1]["status"] for r in by_job.values())),
        distinctLatest={k: len(v) for k, v in labels.items()},
        retryAfterFailure=sum(len(v) > 1 and v[-1][1]["status"] == "observed" for v in by_job.values()),
        retrySha256=sha256("".join(k + "\n" for k in sorted(retry)).encode()).hexdigest(),
        archiveExit=int(any(r["failures"] for r in runs)),
    )
    return by_job


def archive(folder, group, matrix, pins, partial, identifiers):
    proof = matrix["groups"][group]
    jobs = folder / "jobs.jsonl"
    require(jobs == jobs.resolve(), "Linked archive evidence")
    meta = expect(
        checked(folder / "summary.json"),
        group=group,
        batch=matrix["batch"],
        expected=HISTORY[group],
        partial=partial,
        main=pins["main"],
        commit=pins[FE],
        run=proof["run"],
        sha256=proof["frontendSha256"],
        python=matrix["sources"]["backend"]["tree"],
        web=matrix["sources"]["frontend" if group in "AC" else "rust-frontend"]["tree"],
        jobsSha256=digest(jobs),
    )
    if group in "CD":
        expect(meta, binary=proof["binarySha256"], rust=pins[BE])
    with jobs.open() as f:
        records = history(map(json.loads, f), meta, identifiers, group)
    if matrix["batch"] in MATRICES and matrix["batch"] != ORIGINAL:
        if group in "CD":
            expect(meta, worker=WORKER_007)
        for run in meta["runs"]:
            require(
                all(SHA.fullmatch(run.get(k, "")) for k in ("snapshotSha256", "resultsSha256")),
                "Missing run digests",
            )
        selected = archived_jobs(pins[FE])["python" if group in "AB" else "rust"]
        require(records and records.keys() <= selected, "Unreviewed 007 archive job")
    return records


def catalogue():
    return defaultdict(lambda: defaultdict(set))


def archived_labels(history_by_name):
    index = catalogue()
    for series in history_by_name.values():
        if series[0][1]["status"] == "failed":
            for code in series[0][1]["affected"]:
                index[code]["first"].add(series[0][0])
        number, row = series[-1]
        if row["status"] == "failed":
            for code in row["affected"]:
                index[code]["affected"].add(number)
            continue
        evidence = defaultdict(set)
        for kind, items in row["labels"].items():
            for code in items:
                evidence[code].add(kind)
        for code, tags in evidence.items():
            if tags & CONDITIONAL and tags & OBSERVED:
                index[code]["conditional"].add(number)
            elif tags & OBSERVED:
                index[code]["assertion"].add(number)
            else:
                index[code]["indirect"].add(number)
    return index


def check_labels(record, known, out, pointer):
    passed = record["passed"]
    require(
        type(passed) is bool
        and type(record["exit"]) is int
        and type(record["assets"]) is bool
        and record["engine"] in ENGINES
        and record["view"] in ("desktop", "touch")
        and record["case"] in CASES,
        "Invalid browser identity",
    )
    require(
        not passed
        or (record["assets"] and record["exit"] == 0 and record["checks"] and not record.get("failure")),
        "Unverified browser success",
    )
    if not passed:
        failure = TAG.fullmatch(record.get("failure", ""))
        if failure:
            key = failure[1]
            require(key in known, "Unknown failed-stage label")
            out[key]["stop"].add(pointer)
        return
    for tag in record["checks"]:
        match = TAG.fullmatch(tag)
        if not match:
            continue
        key = match[1]
        require(key in known, "Unknown business label")
        require(
            not tag.endswith((".blocked", ".unsupported", ".different", ".gap")),
            "Separate obsolete successful label from business checks",
        )
        out[key]["browser"].add(pointer)


def joint_browser(folder, group, matrix, known, partial=False):
    """Only the originally scheduled inputs can populate the 007 F/W tables."""
    frozen = {k: sorted(v.scope()) for k, v in SUITES.items()}
    require(
        sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest() == JOINT_SCOPE,
        "Review changed 007 suites",
    )
    scope = {name + ".jsonl": set(rows) for name, rows in frozen.items()}
    index = catalogue()
    rows, extras = [], []
    sources, inputs, additional = {}, {}, {}
    for filename, items in browser_files(folder, sources):
        first = filename in scope
        seen = set()
        for n, row in enumerate(items, 1):
            verdict(row, matrix)
            key = identity(row)
            require(key not in seen, "Duplicate browser profile")
            seen.add(key)
            g, case, engine, view = key
            if g != group:
                continue
            result = [filename, str(n), case, engine, view, "通过" if row["passed"] else "未通过"]
            if first:
                inputs[filename] = sources[filename]
                rows.append(result)
                check_labels(row, known, index, len(rows) + 1)
            else:
                additional[filename] = sources[filename]
                extras.append(result)
        require(seen and (not first or seen == scope[filename]), f"Wrong 007 profile selection in {filename}")
    require(rows and (partial or scope.keys() <= sources.keys()), "Incomplete 007 browser suites")
    detail = dict(
        scope=JOINT_SCOPE, primary={k: sources[k] for k in scope if k in sources}, additional=additional
    )
    return index, rows, inputs, extras, detail


def browser(folder, group, matrix, known, partial=False):
    if matrix["batch"] in MATRICES and matrix["batch"] != ORIGINAL:
        return joint_browser(folder, group, matrix, known, partial)[:3]
    index = catalogue()
    rows = []
    inputs = {}
    for p in sorted(folder.glob("*.jsonl")):
        if p.name == "exit-samples.jsonl":
            continue
        require(
            p == p.resolve() and re.fullmatch("[A-Za-z0-9-]+[.]jsonl", p.name), "Unreviewed evidence source"
        )
        before = len(rows)
        seen = set()
        with p.open() as f:
            for n, line in enumerate(f, 1):
                r = json.loads(line)
                if r["group"] != group:
                    continue
                expect(r, batch=matrix["batch"], run=matrix["groups"][group]["run"])
                key = (r["case"], r["engine"], r["view"])
                require(key not in seen, "Duplicate browser profile")
                seen.add(key)
                rows.append([p.name, str(n), *key, "通过" if r["passed"] else "未通过"])
                check_labels(r, known, index, len(rows) + 1)
        if len(rows) > before:
            inputs[p.name] = digest(p)
    require(
        {"clients.jsonl", "events.jsonl", "core.jsonl", "mobile.jsonl", "extended.jsonl"} <= inputs.keys(),
        "Missing browser inputs",
    )
    return index, rows, inputs


def tests(units):
    refs = catalogue()
    for line, r in enumerate(units, 2):
        state = r["本批参考工程"]
        for name in ("关联F", "补查F", "关联W"):
            for k in field(r[name]):
                refs[k][state].add(line)
    return refs


def refs(numbers):
    return [str(v) for v in sorted(numbers)]


def interaction_state(b, a):
    if b["browser"] or a["assertion"] or a["conditional"]:
        return "部分验证"
    return "未测试"


def business_tables(features, interactions, units, browser_index, archive_index):
    rows, summary = [], []
    case_state = {}
    reference = tests(units)
    for item in interactions:
        code = item["W"]
        b, a = browser_index[code], archive_index[code]
        state = interaction_state(b, a)
        if field(item["替换终点"]):
            state = "转查后继"
        else:
            case_state[code] = state
        rows.append(
            [
                code,
                item["替换终点"],
                state,
                refs(b["browser"]),
                refs(b["stop"]),
                refs(a["assertion"]),
                refs(a["conditional"]),
                refs(a["indirect"]),
                refs(a["first"]),
                refs(a["affected"]),
                refs(reference[code]["通过"]),
            ]
        )
    for item in features:
        code = item["F"]
        active = field(item["生效W"])
        count = sum(case_state[w] == "部分验证" for w in active)
        b, t = browser_index[code], reference[code]
        summary.append(
            [
                code,
                str(len(active)),
                str(count),
                refs(b["browser"]),
                refs(b["stop"]),
                refs(t["通过"]),
                refs(t["跳过"]),
                refs(t["仅历史名称"]),
                item["主责操作"],
            ]
        )
    return rows, summary


def report(args):
    group = args.group
    folder = args.folder.absolute()
    root = args.index.absolute()
    out = args.out.absolute()
    if args.partial:
        require(not out.resolve().is_relative_to(ROOT), "Trials stay private")
    else:
        require(args.archive is None, "Read the complete published group from its own folder")
    pins = read_pins(args.pins)
    m, mapping = inputs_for(folder, pins)
    features, interactions, units = definitions(root, include_units=mapping is None)
    identifiers = {r["W"] for r in interactions}
    known = identifiers | {r["F"] for r in features}
    src = args.archive.absolute() if args.archive else folder / ("archive-" + group)
    records = archive(src, group, m, pins, args.partial, identifiers)
    a = archived_labels(records)
    if mapping:
        b, scenarios, inputs, extras, selection = joint_browser(folder, group, m, known, args.partial)
    else:
        b, scenarios, inputs = browser(folder, group, m, known)
    w, f = business_tables(features, interactions, units, b, a)
    out.mkdir()
    table(out / "scenarios.tsv", "来源 行号 场景 内核 设备 结果", scenarios)
    wh = "W 后继 浏览器依据 联调观察 联调中止标签 归档检查 条件或负例 归档间接 归档首轮失败关联 归档末轮失败关联"
    fh = "F 生效交互 有观察交互 联调观察 联调中止标签"
    if mapping:
        table(out / "interactions.tsv", wh, (r[:-1] for r in w))
        table(out / "features.tsv", fh + " 主责操作", (r[:5] + r[-1:] for r in f))
        table(out / "additional.tsv", "来源 行号 场景 内核 设备 结果", extras)
    else:
        table(out / "interactions.tsv", wh + " Python参考", w)
        table(out / "features.tsv", fh + " Python参考 Python跳过 历史标识 主责操作", f)
    counts = dict(
        active=sum(r[2] != "转查后继" for r in w),
        status=Counter(r[2] for r in w),
        sources={
            label: sum(r[2] != "转查后继" and bool(r[i]) for r in w)
            for i, label in enumerate(
                (
                    "scenario",
                    "interrupt",
                    "archived",
                    "conditional",
                    "indirect",
                    "firstFailed",
                    "latestFailed",
                    "python",
                ),
                3,
            )
        },
        features=len(f),
        independent=sum(r[1] == "0" for r in f),
        withObservedInteractions=sum(r[2] != "0" for r in f),
        profiles=Counter(r[-1] for r in scenarios),
    )
    data = dict(
        group=group,
        batch=m["batch"],
        run=m["groups"][group]["run"],
        pins=pins,
        partial=args.partial,
        counts=counts,
        definitions={k: v for k, v in DEFINITIONS.items() if not mapping or not k.startswith("units/")},
        archive=digest(src / "summary.json"),
        jobs=digest(src / "jobs.jsonl"),
        inputs=inputs,
        tables={p.name: digest(p) for p in out.glob("*.tsv")},
    )
    if mapping:
        del counts["sources"]["python"]
        data.update(
            mapping=mapping,
            matrix=MATRICES[m["batch"]],
            joint=selection,
            additionalProfiles=Counter(r[-1] for r in extras),
        )
    with (out / "results.json").open("x") as dest:
        print(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2), file=dest)
    print(group, counts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("pins", "folder", "index", "out"):
        cli.add_argument(name, type=Path)
    cli.add_argument("group", choices=tuple(HISTORY))
    cli.add_argument("--archive", type=Path)
    cli.add_argument("--partial", action="store_true")
    report(cli.parse_args())
