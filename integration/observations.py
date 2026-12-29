"""Keep same-batch direct checks, archived labels, failed inputs and indirect links separate."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from archive_results import FLAGS, KINDS, JOB, SHA
from batch import ROOT, BE, FE, read_pins, require
from coverage_index import table
from paired import CASES, ENGINES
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


def field(value):
    return [] if value == "—" else value.split("|")


def definitions(folder):
    data = []
    for filename, checksum in DEFINITIONS.items():
        path = folder / filename
        require(digest(path) == checksum, "Update product or test index before continuing")
        with path.open() as f:
            data.append(list(csv.DictReader(f, delimiter="\t")))
    features, interactions, units = data
    current = {r["W"] for r in interactions if not field(r["替换终点"])}
    all_f = {r["F"] for r in features}
    require(len(current) == 7152 and len(interactions) == 7158 and len(all_f) == 1442, "Missing definition")
    require(all(set(field(r["替换终点"])) <= current for r in interactions), "Unknown replacement")
    require(all(set(field(r["生效W"])) <= current for r in features), "Unknown W")
    return features, interactions, units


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
        return history(map(json.loads, f), meta, identifiers, group)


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


def browser(folder, group, matrix, known):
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
    m = checked(folder / "matrix.json")
    for k, v in pins.items():
        expect(m["branches"][k], commit=v)
    features, interactions, units = definitions(root)
    identifiers = {r["W"] for r in interactions}
    known = identifiers | {r["F"] for r in features}
    src = args.archive.absolute() if args.archive else folder / ("archive-" + group)
    records = archive(src, group, m, pins, args.partial, identifiers)
    a = archived_labels(records)
    b, scenarios, inputs = browser(folder, group, m, known)
    w, f = business_tables(features, interactions, units, b, a)
    out.mkdir()
    table(out / "scenarios.tsv", "来源 行号 场景 内核 设备 结果", scenarios)
    table(
        out / "interactions.tsv",
        "W 后继 浏览器依据 联调观察 联调中止标签 归档检查 条件或负例 归档间接 归档首轮失败关联 归档末轮失败关联 Python参考",
        w,
    )
    table(
        out / "features.tsv",
        "F 生效交互 有观察交互 联调观察 联调中止标签 Python参考 Python跳过 历史标识 主责操作",
        f,
    )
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
        definitions=DEFINITIONS,
        archive=digest(src / "summary.json"),
        jobs=digest(src / "jobs.jsonl"),
        inputs=inputs,
        tables={p.name: digest(p) for p in out.glob("*.tsv")},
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
