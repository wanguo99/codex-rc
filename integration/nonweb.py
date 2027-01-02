"""Trace batch 001 features without a current W to tests, never to an inferred business verdict."""

import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import tarfile

from batch import BE, FE, ROOT, git, read_pins, require, validate
from coverage_index import index, jsonlines, latest, table
from observations import definitions, field
from scripts.build.common import digest
from service_lab import ADAPTERS, suite_names
from service_results import CATALOG
from verify_matrix import expect

PUBLISHED = "faa28759460d627b536176dbc324a1b733c8c47d"
ACCEPTANCE = ROOT / "docs/acceptance/001"
COMPARISON = ROOT / "docs/comparison/001"
REVIEW = COMPARISON / "nonweb/review.tsv"
LOCATION = re.compile(r"scripts/test_rust_([a-z0-9_]+)\.py:([1-9]\d*)(?:-([1-9]\d*))?")
COMMAND = re.compile(r"(?<![\w./-])scripts/test_rust_([a-z0-9_]+)\.py(?![\w./-])")
LOOP = re.compile(
    r'for (\w+) in ([a-z0-9_ ]+); do \.venv/bin/python -B "scripts/test_rust_\$(?:\{(\w+)\}|(\w+))\.py"'
)
STATES = {"部分验证", "环境受限", "未测试", "不适用", "未通过"}


def rust_names(sources):
    """Only the pinned layout is supported. Match the exact name digest before using any row."""
    rows = {}
    for path, content in sorted(sources.items()):
        parts = path.removeprefix("rust/src/").removesuffix(".rs").split("/")
        if parts[-1] in ("main", "mod"):
            parts.pop()
        scope = []
        lines = content.splitlines()
        for i, line in enumerate(lines):
            if module := re.fullmatch(r"mod (\w+) \{", line):
                scope = [module[1]]
            if line == "}":
                scope = []
            if not re.match(r"\s*#\[(?:tokio::)?test(?:\]|\()", line):
                continue
            pos = i + 1
            while pos < len(lines) and lines[pos].lstrip().startswith("#["):
                pos += 1
            fn = pos < len(lines) and re.match(r"\s*(?:async )?fn (\w+)\(", lines[pos])
            require(fn, "Review Rust test declaration")
            name = "::".join([*parts, *scope, fn[1]])
            require(name not in rows, "Duplicate Rust test name")
            status = "通过"
            if path == "rust/src/platform/windows.rs":
                status = "未编入 Linux"
            elif any(l.lstrip().startswith("#[ignore") for l in lines[i + 1 : pos]):
                status = "默认跳过"
            rows[name] = (f"{path}:{pos + 1}", status)
    return rows


def cargo(commit, runs):
    data = git(ROOT, "archive", commit, "rust/src")
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        rows = rust_names(
            {
                member.name: archive.extractfile(member).read().decode()
                for member in archive
                if member.isfile() and member.name.endswith(".rs")
            }
        )
    passed = sorted(k for k, (_, state) in rows.items() if state == "通过")
    ignored = sorted(k for k, (_, state) in rows.items() if state == "默认跳过")
    require((len(rows), len(passed), len(ignored)) == (505, 496, 4), "Review target-specific tests")
    require(len(runs) == len({r["run"] for r in runs}) == 3, "Missing Cargo run")
    for result in runs:
        expect(
            result,
            passed=len(passed),
            ignored=ignored,
            passedNamesSha256=sha256("\n".join(passed).encode()).hexdigest(),
        )
    return rows


def python_links(units):
    result = defaultdict(lambda: defaultdict(list))
    for lineno, r in enumerate(units, 2):
        for feature in field(r["关联F"]):
            if r["U"] != "—":
                require(r["本批参考工程"] in {"通过", "跳过", "仅历史名称"}, "Unknown reference status")
                result[feature][r["本批参考工程"]].append(r["U"])
        if field(r["补查F"]):
            expect(r, U="—", 本批参考工程="通过")
            for feature in field(r["补查F"]):
                result[feature]["补查"].append(str(lineno))
    return result


def scripts(record):
    """Read literal references and the two reviewed loop formats. Never evaluate the command."""
    result = defaultdict(list)
    for location in record["locations"]:
        match = LOCATION.fullmatch(location)
        if match:
            result[match[1]].append(location.split(":")[1])
    command = record.get("evidence", {}).get("command", "")
    for name in COMMAND.findall(command):
        result[name].append("命令")
    for var, names, braced, plain in LOOP.findall(command):
        require(var == (braced or plain), "Unexpected shell variable")
        for name in names.split():
            result[name].append("命令循环")
    return result


@lru_cache(maxsize=None)
def objects(commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "Bad script source")
    entries = git(ROOT, "ls-tree", commit, "scripts/").decode().splitlines()
    return {
        m[2]: m[1]
        for row in entries
        if (m := re.fullmatch(r"100(?:644|755) blob ([0-9a-f]{40})\tscripts/test_rust_([a-z0-9_]+)\.py", row))
    }


@lru_cache(maxsize=None)
def script_lines(oid):
    return len(git(ROOT, "cat-file", "blob", oid).splitlines())


def origin(record, suite, pointers, commit):
    before = objects(record["commit"]).get(suite)
    current = objects(commit)[suite]
    for pos in pointers:
        if pos in ("命令", "命令循环"):
            continue
        first, _, last = pos.partition("-")
        require(
            before and 0 < int(first) <= int(last or first) <= script_lines(before), "Unknown test location"
        )
    return "原提交无文件" if not before else "相同" if before == current else "有变化"


def service_rows(service, matrix, group, approved):
    proof = matrix["groups"][group]
    expect(
        service,
        batch=matrix["batch"],
        group=group,
        run=proof["run"],
        binarySha256=proof["binarySha256"],
        inventory=CATALOG,
        attempted=len(approved),
        excluded=["soak"],
    )
    records = service["attempts"]
    require(records.keys() == set(approved), "Wrong set of short suites")
    output = {}
    for name, history in records.items():
        require(history and history[0]["mode"] == "initial", "Missing initial attempt")
        require(all(h["exit"] for h in history[:-1]), "Repeat after success")
        for retry in history[1:]:
            require(
                retry["mode"] == "repeat" or (retry["mode"] == "adapted" and name in ADAPTERS),
                "Unapproved retry",
            )
        for attempt in history:
            require(
                type(attempt["exit"]) is int and re.fullmatch("[0-9a-f]{64}", attempt["log"]),
                "Bad exit or log",
            )
            if attempt["exit"] == 0:
                require(
                    type(attempt.get("samples")) is int
                    and attempt["samples"] >= 0
                    and re.fullmatch("[0-9a-f]{64}", attempt.get("capture", "")),
                    "Missing suite capture",
                )
            else:
                require(not {"samples", "capture"} & attempt.keys(), "Failed suite cannot supply samples")
        output[name] = [
            " ".join(f"{row['mode']}={row['exit']}" for row in history),
            str(history[-1]["samples"]) if history[-1]["exit"] == 0 else "",
        ]
    expect(
        service,
        initialFailures=sorted(k for k, h in records.items() if h[0]["exit"]),
        remainingFailures=sorted(k for k, h in records.items() if h[-1]["exit"]),
        noHttpSamples=sorted(k for k, h in records.items() if h[-1].get("samples") == 0),
        adaptedPasses=sorted(
            k for k, h in records.items() if h[-1]["mode"] == "adapted" and not h[-1]["exit"]
        ),
    )
    return output


def review_rows(rows, gaps, approved, tests, files):
    require([r["F"] for r in rows] == sorted(gaps), "Review must cover each gap once")
    linked = defaultdict(list)
    active = {loc for loc, s in tests.values() if s == "通过"}
    for row in rows:
        expect(row, 名称=gaps[row["F"]]["名称"])
        require(
            None not in row
            and all(row.values())
            and row["结论"] in STATES
            and row["已核对范围"] != "—"
            and row["缺口或适用限制"] != "—",
            "Incomplete review",
        )
        for column, choices in (("C专项", approved), ("Cargo定位", active), ("其他证据", files)):
            ids = field(row[column])
            require(len(set(ids)) == len(ids) and set(ids) <= set(choices), "Unknown or duplicate " + column)
        for path in field(row["Cargo定位"]):
            linked[path].append(row["F"])
    return {r["F"]: r for r in rows}, linked


def supplement(data, review):
    direct = defaultdict(lambda: defaultdict(list))
    for name, case in data["cases"].items():
        feature, status = case["feature"], case["status"]
        require(feature in review and status in {"ok", "failure"}, "Unexpected reference case")
        require(status == "ok" or review[feature]["结论"] == "未通过", "Missing failure in review")
        direct[feature][status].append(name)
    expect(data, counts=dict(Counter(c["status"] for c in data["cases"].values())))
    require(
        set(direct) == {k for k, r in review.items() if "direct.json" in field(r["其他证据"])},
        "Reference cases missing from review",
    )
    return direct


def web_tools(pins, locks):
    versions = {"vite": "7.3.8", "terser": "5.51.4", "@vitejs/plugin-vue": "6.0.10"}
    for branch, folder in (("main", "frontend"), (FE, "rust-frontend")):
        sources = {}
        for filename in ("package.json", "package-lock.json"):
            path = folder + "/" + filename
            data = git(ROOT, "show", pins[branch] + ":" + path)
            require(sha256(data).hexdigest() == locks[path], "Unexpected package source")
            sources[filename] = json.loads(data)
        packages = sources["package-lock.json"]["packages"]
        for name, version in versions.items():
            for root in (sources["package.json"], packages[""]):
                require(root["devDependencies"][name] == version, "Different tool declaration")
            entry = expect(packages["node_modules/" + name], version=version)
            archive = name.rsplit("/", 1)[-1] + "-" + version + ".tgz"
            require(
                entry["resolved"].endswith("/" + archive) and entry["integrity"],
                "Missing archive name or integrity field",
            )
    return versions


def build(pins, dest, include_d=False):
    validate(pins)
    files = {}

    def published(path):
        data = path.read_bytes()
        key = path.relative_to(ROOT).as_posix()
        require(
            path == path.resolve() and git(ROOT, "show", PUBLISHED + ":" + key) == data,
            "Changed input " + key,
        )
        files[key] = sha256(data).hexdigest()
        return json.loads(data) if path.suffix == ".json" else None

    matrix = published(ACCEPTANCE / "matrix.json")
    require({k: v["commit"] for k, v in matrix["branches"].items()} == pins, "Other batch")
    versions = expect(published(ACCEPTANCE / "versions.json"), batch=matrix["batch"])
    tools = web_tools(pins, versions["locks"])
    features, _, units = definitions(COMPARISON)
    for name in ("features.tsv", "units/python.tsv", "interactions.tsv"):
        published(COMPARISON / name)
    metadata = published(COMPARISON / "units/summary.json")
    expect(metadata, batch=matrix["batch"], main=pins["main"], sha256=digest(COMPARISON / "units/python.tsv"))
    engineering = {}
    for filename, checksum in metadata["inputs"].items():
        obj = published(ACCEPTANCE / filename)
        group = obj["group"]
        expect(obj, matrix=matrix["batch"], binarySha256=matrix["groups"][group]["binarySha256"])
        engineering[group] = obj
        require(digest(ACCEPTANCE / filename) == checksum, "Changed reference build")
    extra = {}
    for name in ("maintenance", "personal", "quality", "rust-queue", "native", "direct", "models"):
        data = published(ACCEPTANCE / (name + ".json"))
        extra[name] = expect(data, batch=matrix["batch"])
    expect(published(ACCEPTANCE / "original-package.json"), commit=pins["main"], dirty=False)
    for name in ("blank", "blank-other", "blank-B-repeat", "blank-ACD-repeat"):
        published(ACCEPTANCE / (name + ".jsonl"))
    runs = extra["native"]["cargo"]
    require(
        {r["run"] for r in runs}
        == {engineering["C"]["run"], engineering["D"]["run"], engineering["C"]["separateBackend"]["run"]},
        "Cargo and engineering runs differ",
    )
    tests = cargo(pins[BE], runs)
    approved = suite_names(pins)
    reports = {"C": published(ACCEPTANCE / "service-C.json")}
    if include_d:
        path = ACCEPTANCE / "service-D.json"
        data = path.read_bytes()
        require(
            path == path.resolve() and data == git(ROOT, "show", "HEAD:" + path.relative_to(ROOT).as_posix()),
            "Use published D",
        )
        reports["D"] = json.loads(data)
        files[path.relative_to(ROOT).as_posix()] = sha256(data).hexdigest()
    attempts = {k: service_rows(r, matrix, k, approved) for k, r in reports.items()}
    backend = index(jsonlines(pins[BE], "docs/progress/backend.jsonl"), "backend")
    refs = python_links(units)
    selected = {r["F"]: r for r in features if not field(r["生效W"])}
    gaps = {k: v for k, v in selected.items() if not refs[k]["通过"] and not refs[k]["补查"]}
    require((len(selected), len(gaps)) == (500, 67), "Change in no-W scope")
    require(REVIEW == REVIEW.resolve(), "Unexpected review location")
    evidence = {Path(k).name for k in files if (ROOT / k).parent == ACCEPTANCE}
    with REVIEW.open(encoding="utf-8", newline="") as stream:
        review, linked = review_rows(
            list(csv.DictReader(stream, delimiter="\t")), gaps, approved, tests, evidence
        )
    files[REVIEW.relative_to(ROOT).as_posix()] = digest(REVIEW)
    direct = supplement(expect(extra["direct"], python=pins["main"]), review)
    from_ledger, from_review = defaultdict(list), defaultdict(list)
    for feature, row in review.items():
        for name in field(row["C专项"]):
            from_review[name].append(feature)
    rows, links = [], []
    for feature, entry in selected.items():
        record = latest(backend[feature])
        require(
            (entry["Rust记录"], entry["来源提交"]) == (record["status"], record["commit"]), "Wrong version"
        )
        pointers = scripts(record)
        for name, loc in sorted(pointers.items()):
            change = origin(record, name, loc, pins[BE])
            observed = [item for side in attempts.values() for item in side.get(name, ["范围外", ""])]
            links.append([feature, name, loc, record["commit"], change, *observed])
            if name in attempts["C"]:
                from_ledger[name].append(feature)
        u = refs[feature]
        repeat = direct[feature]
        rows.append(
            [
                feature,
                entry["名称"],
                entry["验收入口"],
                entry["主责操作"],
                entry["主线证据类型"],
                u["通过"],
                u["补查"],
                u["跳过"],
                u["仅历史名称"],
                repeat["ok"],
                repeat["failure"],
                entry["Rust记录"],
                sorted(pointers.keys() & set(approved)),
                sorted(pointers.keys() - set(approved)),
                review.get(feature, {}).get("结论", ""),
                entry["无直接交互或用例时的验收条件"],
                entry["主线证据"],
                record["commit"],
            ]
        )
    dest.mkdir(mode=0o700)
    table(
        dest / "features.tsv",
        "F 名称 入口 主责操作 主线证据类型 参考工程通过U 参考工程补查行 参考工程跳过U 仅历史名称U 主线补测通过 主线补测失败 "
        "Rust台账状态 台账指向短测 台账指向其他脚本 人工复核 主线验收条件 主线证据 Rust来源提交",
        rows,
    )
    sides = " ".join(f"{group}尝试和退出码 {group}末次采样" for group in attempts)
    table(dest / "suites.tsv", "F 专项名 台账行号或命令 实现提交 测试文件与实现提交对照 " + sides, links)
    table(
        dest / "service.tsv",
        "专项名 台账引用F 人工复核F " + sides,
        [
            [
                name,
                from_ledger.get(name, []),
                from_review.get(name, []),
                *(v for g in attempts.values() for v in g[name]),
            ]
            for name in sorted(approved)
        ],
    )
    table(
        dest / "rust.tsv",
        "测试标识 固定源码 Linux默认测试 人工复核F",
        [[name, path, state, linked.get(path, [])] for name, (path, state) in sorted(tests.items())],
    )

    def counts(records):
        return dict(
            features=len({r[0] for r in records}), suites=len({r[1] for r in records}), links=len(records)
        )

    def summary(records):
        return dict(all=counts(records), short=counts([r for r in records if r[1] in attempts["C"]]))

    def sources(facts):
        return dict(
            features=sum(bool(row) for row in facts),
            references=len({x for row in facts for x in row}),
            links=sum(map(len, facts)),
        )

    run = dict(
        batch=matrix["batch"],
        published=PUBLISHED,
        backend=pins[BE],
        inputs=files,
        features=len(rows),
        entry=Counter(r[2] for r in rows),
        upstream=Counter(r[11] for r in rows),
        python={
            label: sources([r[i] for r in rows])
            for i, label in enumerate(
                ("pass", "addedLines", "skip", "removed", "supplementPass", "supplementFail"), 5
            )
        },
        gaps=len(gaps),
        reviewed=Counter(r["结论"] for r in review.values()),
        reviewSources={
            key: sources([field(r[key]) for r in review.values()])
            for key in ("C专项", "Cargo定位", "其他证据")
        },
        gapTypes=Counter(r["主线证据类型"] for r in gaps.values()),
        webTools=tools,
        cargo=Counter(state for _, state in tests.values()),
        references=dict(
            combined=summary(links),
            paths=summary([r for r in links if any(loc[0].isdigit() for loc in r[2])]),
            commands=summary([r for r in links if any(loc.startswith("命令") for loc in r[2])]),
            scriptChanges=Counter(r[4] for r in links),
        ),
        service={
            group: dict(
                run=report["run"],
                suites=report["attempted"],
                withoutSamples=len(report["noHttpSamples"]),
                firstFailures=report["initialFailures"],
                stillFailing=report["remainingFailures"],
                adapted=report["adaptedPasses"],
            )
            for group, report in reports.items()
        },
    )
    with (dest / "summary.json").open("x", encoding="utf-8") as stream:
        print(json.dumps(run, indent=2, sort_keys=True, ensure_ascii=False), file=stream)
    return run


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pins", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--include-d", action="store_true", help="Append results from a committed service-D.json"
    )
    args = cli.parse_args()
    result = build(read_pins(args.pins), args.output, args.include_d)
    print(result["features"], result["gaps"], result["reviewed"], result["references"]["combined"])
