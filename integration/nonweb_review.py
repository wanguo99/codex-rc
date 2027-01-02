"""Recalculate 007 non-page evidence, review the 67 gaps and track 18 historical exclusions."""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import csv
from hashlib import sha256
import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import backlog
from batch import BE, ROOT, git
from browser_matrix import verdict
from coverage_index import build, index, jsonlines, latest
from joint import SUITES
from nonweb import origin, python_links, rust_names, scripts, web_tools
from nonweb_review_notes import LEGACY, REVIEW
from observations import field
from protocol_review import history, model_checks
from protocol_review_inputs import DEFINITIONS, INDEX, PAIRS, PINS, SOURCE, Inputs
from scripts.build.common import digest, require
from unit_index import report as unit_report
from verify_matrix import checked, expect


def tsv(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def immutable_indexes(inputs, parent):
    """Regenerate the feature and Python table before reading a single verdict."""
    with TemporaryDirectory(dir=parent) as tmp:
        ledger = Path(tmp) / "ledger"
        units = Path(tmp) / "units"
        build(inputs.pins, ledger)
        for name, expected in inputs.ledger["tables"].items():
            require(digest(ledger / name) == expected, "007 ledger changed: " + name)
        features = tsv(ledger / "features.tsv")
        summary = inputs.bind(INDEX / "units/summary.json")
        for name, expected in checked(summary)["inputs"].items():
            require(digest(inputs.bind(SOURCE / name)) == expected, "Changed engineering receipt")
        with redirect_stdout(io.StringIO()):
            unit_report(SimpleNamespace(pins=PINS, acceptance=SOURCE, out=units))
        require(digest(units / "summary.json") == digest(summary), "007 unit reconciliation changed")
        shared = inputs.bind(DEFINITIONS / "units/python.tsv")
        require(digest(units / "python.tsv") == digest(shared), "Python table no longer shareable")
        return features, python_links(tsv(units / "python.tsv"))


def engineering(inputs):
    quality = inputs.read("quality")
    for group, proof in inputs.groups.items():
        path = inputs.bind(SOURCE / f"engineering-{group}.json")
        record = expect(
            checked(path),
            group=group,
            matrix=inputs.matrix["batch"],
            binarySha256=proof["binarySha256"],
            frontendSha256=proof["frontendSha256"],
            sameBinary=True,
        )
        expect(quality["runs"][group], receipt=digest(path), run=record["run"], web=proof["frontendSha256"])
        for name in ("contract", "framework", "frontend", "integration", "backend"):
            if group in "CD" and name == "backend":
                expect(record["suites"][name], status="incomplete", exit=2)
            else:
                expect(record["suites"][name], status="verified")
    return quality["runs"]


def verify_cargo(names, runs, expected):
    passed = sorted(k for k, (_, state) in names.items() if state == "通过")
    skipped = sorted(k for k, (_, state) in names.items() if state == "默认跳过")
    require((len(names), len(passed), len(skipped)) == (508, 499, 4), "Changed Rust methods")
    require(len(runs) == len(expected) == 2 and {r["run"] for r in runs} == set(expected), "Missing run")
    for row in runs:
        expect(
            row,
            passed=len(passed),
            ignored=skipped,
            passedNamesSha256=sha256("\n".join(passed).encode()).hexdigest(),
            log=expected[row["run"]],
        )


def rust(inputs, runs):
    raw = git(ROOT, "archive", inputs.pins[BE], "rust/src")
    with tarfile.open(fileobj=io.BytesIO(raw)) as files:
        names = rust_names(
            {
                m.name: files.extractfile(m).read().decode()
                for m in files
                if m.isfile() and m.name.endswith(".rs")
            }
        )
    native = inputs.read("native")
    verify_cargo(names, native["cargo"], {runs[g]["run"]: runs[g]["log"] for g in PAIRS})
    expect(
        native["legacy"], run=inputs.groups["C"]["run"], explicitRustState=True, markerChecksPerSide=5, exit=0
    )
    expect(native["filtered"], personalImport=True, managedProbe=5, releaseVectors=16, releaseChain=8)
    return names


def supporting(inputs):
    main, backend = inputs.pins["main"], inputs.pins[BE]
    data = expect(inputs.read("maintenance"), python=main, rust=backend)
    for group, proof in inputs.groups.items():
        expect(
            data["groups"][group],
            binary=proof["binarySha256"],
            run=proof["run"],
            feature="F24-030",
            exit=0,
            stderrBytes=0,
            remaining=dict(home=0, tmp=0, work=0),
            passed=True,
            match=True,
            arguments=["version" if group in "AB" else "--version"],
            expected="0.0.5" if group in "AB" else "codex-rc 0.0.4",
        )
    queue = expect(data["queue"], exit=0)["cases"]
    require(
        Counter(r["feature"] for r in queue.values() if r["status"] == "ok") == {"F18-017": 4, "F22-046": 1}
        and len(queue) == 5,
        "Queue evidence changed",
    )
    expect(
        inputs.read("rust-queue"),
        rust=backend,
        mode="isolated-excerpts",
        feature="F18-017",
        tests=["memory", "newer", "overflow", "retry", "scope"],
    )
    local = expect(inputs.read("local-helpers"), main=main)
    for name, checksum in local["sources"].items():
        require(sha256(git(ROOT, "show", main + ":" + name)).hexdigest() == checksum, "Changed local script")
    for feature in ("F24-079", "F24-130"):
        row = expect(local["features"][feature], scope="static", runtime="not-run")
        require(row["checks"] and all(v is True for v in row["checks"].values()), "Template mismatch")
    launcher = expect(local["features"]["F24-131"], scope="stub", matched=27)
    require(len(launcher["cases"]) == 27 and all(r["matched"] is True for r in launcher["cases"]), "Bad stub")
    for name, key, expected in (("personal", "cases", 7), ("migration-offline", "results", 3)):
        records = expect(inputs.read(name), source=main, rust=backend)[key]
        require(Counter(r["group"] for r in records) == {"C": expected, "D": expected}, "Missing copy tests")
        for record in records:
            expect(record, passed=True, exit=0)
            if name == "personal":
                proof = inputs.groups[record["group"]]
                expect(record, binary=proof["binarySha256"], run=proof["run"])
    web_tools(inputs.pins, inputs.read("versions")["locks"])
    model_checks(inputs)
    retention = expect(inputs.read("preference-retention"), pins=inputs.pins)
    for group, proof in inputs.groups.items():
        item = retention["groups"][group]
        expect(item, run=proof["run"], binarySha256=proof["binarySha256"], passed=True, exit=0)
        require(len(item["steps"]) == 10 and all(row["matches"] for row in item["steps"]), "Lost preference")


def direct_tests(inputs, gaps):
    receipt = expect(
        inputs.read("direct"), python=inputs.pins["main"], counts={"failure": 1, "ok": 16}, exit=1
    )
    expect(receipt, counts=dict(Counter(r["status"] for r in receipt["cases"].values())))
    result = defaultdict(lambda: defaultdict(list))
    for name, row in receipt["cases"].items():
        f = row["feature"]
        require(f in gaps and f.replace("-", "_") in name, "Wrong direct attribution")
        if row["status"] == "failure":
            require(
                f == "F19-007" and name == "DirectReads.test_F19_007_empty_name", "Reassess direct failure"
            )
        result[f][row["status"]].append(name)
    require(len(result) == 14, "Changed direct checks")
    return result


def package(inputs):
    """Accept only an explicit 007 recheck of the same old package, never as a 007 build."""
    path = SOURCE / "original-review.json"
    if not path.is_file():
        require(inputs.pending, "Missing independent package review")
        inputs.missing.append(path.name)
        return False
    original = inputs.bind(SOURCE.parent / "001/original-package.json")
    require(
        digest(original) == "715cee4a34a2fa33ee9f3cf8f58ca0e8b37540ac7194d5ae4a93ca599b533c49",
        "Reassess new source package",
    )
    review = expect(
        checked(inputs.bind(path)),
        review="same-package",
        originalRecordSha256=digest(original),
        package=checked(original),
        newBuild=False,
        releaseApproved=False,
    )
    current = expect(
        review["matrices"]["007"],
        batch=inputs.matrix["batch"],
        matrix=digest(SOURCE / "matrix.json"),
        versions=inputs.matrix["versions"],
    )
    expect(
        current["matches"],
        serviceSha256=["A"],
        frontendSha256=["A", "C"],
        binarySha256=[],
        stagedFrontendSha256=[],
    )
    for g, proof in inputs.groups.items():
        item = expect(
            current["groups"][g],
            run=proof["run"],
            binarySha256=proof["binarySha256"],
            frontendSha256=proof["frontendSha256"],
        )
        expect(item["engineering"], sha256=digest(SOURCE / f"engineering-{g}.json"))
    return True


def blanks(inputs):
    """Only an entire published joint suite can supply page observations."""
    if not (SOURCE / "blank.jsonl").is_file():
        require(inputs.pending, "Missing blank.jsonl")
        inputs.missing.append("blank.jsonl")
        return []
    missing = SUITES["blank"].scope()
    result = []
    for row in inputs.lines("blank"):
        key = tuple(row[k] for k in ("group", "case", "engine", "view"))
        require(key in missing, "Extra or duplicate blank case")
        missing.remove(key)
        state = verdict(row, inputs.matrix)
        result.append([*key, state, row.get("failure", ""), row.get("checks", [])])
    require(not missing, "Partial blank pages")
    return result


def split(text):
    return [] if text == "-" else text.split()


def attempt_summary(inputs, name, pair):
    if name not in inputs.approved:
        return ["范围外", ""]
    if pair not in inputs.services:
        return ["待回执", ""]
    rows = inputs.services[pair]["attempts"][name]
    return [history(rows), rows[-1].get("samples", "")]


def counts_by_suite(inputs, name):
    return [value for group in PAIRS for value in attempt_summary(inputs, name, group)]


def suite_notes(inputs, names, pair):
    result = []
    for name in names:
        require(name in inputs.approved, "Not a short suite")
        attempts, _ = attempt_summary(inputs, name, pair)
        result.append(name + " " + (" ".join(attempts) if isinstance(attempts, list) else attempts))
    return result


def evidence(inputs, names):
    files = [name + ".json" for name in split(names)]
    for filename in files:
        key = str((SOURCE / filename).relative_to(ROOT))
        require(key in inputs.inputs, "Review references unverified receipt: " + filename)
    return files


def checked_review(inputs, gaps, tests, direct, blank, rechecked):
    rows = []
    methods = defaultdict(list)
    suites = defaultdict(list)
    status = {}
    passed = {location for location, result in tests.values() if result == "通过"}
    for line in REVIEW.splitlines():
        f, state, suite, pointers, receipts, scope, limit = line.split("|")
        require(f in gaps and f not in status, "Unexpected review row")
        locations = ["rust/src/" + x for x in split(pointers)]
        require(set(locations) <= passed, "Unknown or skipped Rust test")
        for path in locations:
            methods[path].append(f)
        names = split(suite)
        for name in names:
            suites[name].append(f)
        sources = evidence(inputs, receipts)
        require(("direct.json" in sources) == (f in direct), "Missing direct reference")
        if locations and "native.json" not in sources:
            sources.append("native.json")
        if state == "部分验证" and not sources:
            require(names, "Partial review without evidence")
            if len(inputs.services) < 2:
                state = "待核对"
            elif not any(not s["attempts"][n][-1]["exit"] for s in inputs.services.values() for n in names):
                state = "阻塞"
        if blank and f in {"F11-002", "F11-006"}:
            sources.append("blank.jsonl")
        if rechecked and f in {
            "F24-058",
            "F24-059",
            "F24-077",
            "F24-094",
            "F24-099",
            "F24-102",
            "F24-103",
            "F24-111",
            "F24-153",
            "F24-154",
            "F24-159",
        }:
            sources.append("original-review.json")
            if f == "F24-099":
                state = "既有包复核"
                scope = "复核原独立包的 46 项保留资源与 351 项公开文件，沿用原构建"
                limit = "未从本批四个组合独立取得相同的历史资源计数"
        status[f] = state
        rows.append(
            [
                f,
                gaps[f]["名称"],
                state,
                *(suite_notes(inputs, names, pair) for pair in PAIRS),
                locations,
                sources,
                scope,
                limit,
            ]
        )
    require(list(status) == sorted(gaps), "Review must cover all 67 gaps in order")
    return rows, methods, suites, status


def legacy(inputs, features, backend):
    result = []
    historical = {f for f, item in backend.items() if latest(item)["status"] == "不适用"}
    for line in LEGACY.splitlines():
        f, scope, receipts, suite, limit = line.split("|")
        record = latest(backend[f])
        result.append(
            [
                f,
                features[f]["名称"],
                features[f]["生效W"],
                record["status"],
                record["commit"],
                scope,
                evidence(inputs, receipts),
                *(suite_notes(inputs, split(suite), pair) for pair in PAIRS),
                limit,
            ]
        )
    require(
        len(result) == 18 and [r[0] for r in result] == sorted(historical), "Reassess historical exclusions"
    )
    require([r[0] for r in result if field(r[2])] == ["F02-016"], "Check interaction coverage")
    return result


def historical_queue(features, selected):
    """Trace the 97 non-page members of the original 113 without reusing a previous verdict."""
    old = index(jsonlines(backlog.PREVIOUS, "docs/progress/backend.jsonl"), "old backend")
    pending, nonpage = backlog.groups(old, backlog.queue(old))
    versions = {w for f in backlog.VERSIONS | {backlog.REGRESSION} for w in field(features[f]["生效W"])}
    require(len(pending) == 113 and len(versions) == 120, "Review historical version split")
    require(len(nonpage) == 97 and nonpage <= selected.keys(), "Review historical no-W IDs")
    return {f: [old[f]["queue"]["order"], latest(old[f])["status"]] for f in nonpage}


def report(dest, pending=False):
    inputs = Inputs(pending)
    inputs.bind(Path(__file__).with_name("nonweb_review_notes.py").absolute())
    entries, units = immutable_indexes(inputs, dest.absolute().parent)
    features = {row["F"]: row for row in entries}
    selected = {f: r for f, r in features.items() if not field(r["生效W"])}
    gaps = {f: r for f, r in selected.items() if not units[f]["通过"] and not units[f]["补查"]}
    require((len(features), len(selected), len(gaps)) == (1442, 500, 67), "Changed non-page scope")
    backend = index(jsonlines(inputs.pins[BE], "docs/progress/backend.jsonl"), "BE")
    for f, entry in features.items():
        record = latest(backend[f])
        expect(entry, Rust记录=record["status"], 来源提交=record["commit"])
    tests = rust(inputs, engineering(inputs))
    supporting(inputs)
    direct = direct_tests(inputs, gaps)
    blank = blanks(inputs)
    review, links, notes, state = checked_review(inputs, gaps, tests, direct, blank, package(inputs))
    exclusions = legacy(inputs, features, backend)
    previous = historical_queue(features, selected)
    rows, suites = [], []
    from_ledger = defaultdict(list)
    for f, feature in sorted(selected.items()):
        record = latest(backend[f])
        names = scripts(record)
        for name, locations in sorted(names.items()):
            changed = origin(record, name, locations, inputs.pins[BE])
            from_ledger[name].append(f)
            suites.append([f, name, locations, record["commit"], changed, *counts_by_suite(inputs, name)])
        ref = units[f]
        rows.append(
            [
                f,
                feature["名称"],
                feature["验收入口"],
                feature["主责操作"],
                feature["主线证据类型"],
                ref["通过"],
                ref["补查"],
                ref["跳过"],
                ref["仅历史名称"],
                direct[f]["ok"],
                direct[f]["failure"],
                record["status"],
                sorted(names.keys() & set(inputs.approved)),
                sorted(names.keys() - set(inputs.approved)),
                state.get(f, ""),
                feature["无直接交互或用例时的验收条件"],
                feature["主线证据"],
                record["commit"],
                *previous.get(f, ["", ""]),
            ]
        )
    attempts = [
        [name, *counts_by_suite(inputs, name), from_ledger.get(name, []), notes[name]]
        for name in sorted(inputs.approved)
    ]
    cargo = [[name, loc, status, links[loc]] for name, (loc, status) in sorted(tests.items())]
    sides = "C历次退出 C末次样本 D历次退出 D末次样本"
    header = (
        "F 名称 入口 主责操作 主线证据类型 参考工程通过U 参考工程补查行 参考工程跳过U 仅历史名称U 主线补测通过 "
        "主线补测失败 Rust台账状态 台账指向短测 台账指向其他脚本 人工复核 主线验收条件 主线证据 Rust来源提交 "
        "历史97项原队列号 历史97项原状态"
    )
    tables = {
        "features": (header, rows),
        "suites": ("F 专项 台账定位 来源提交 脚本变化 " + sides, suites),
        "service": ("专项 " + sides + " 台账关联F 人工复核F", attempts),
        "rust": ("Cargo用例 固定源码 CD默认运行 复核关联F", cargo),
        "review": ("F 名称 复核分类 C专项 D专项 Cargo定位 其他证据 取证范围 未验边界", review),
        "legacy": ("F 名称 生效W 原记录 来源提交 本次判定 其他证据 C专项 D专项 仍需处理的范围", exclusions),
    }
    if blank:
        tables["blank"] = ("组合 场景 内核 视图 结果 停止位置 已达断言", blank)
    counts = {
        "noWeb": len(rows),
        "gaps": len(gaps),
        "references": sum(bool(r[5] or r[6]) for r in rows),
        "review": Counter(state.values()),
        "legacy": Counter(r[5] for r in exclusions),
        "historicalQueue": {
            "source": backlog.PREVIOUS,
            "then": Counter(v[1] for v in previous.values()),
            "now": Counter(features[f]["Rust记录"] for f in previous),
            "alsoInReview": len(previous.keys() & gaps.keys()),
        },
        "suites": len(from_ledger),
        "linked": len({r[0] for r in suites}),
        "shortLinked": len({r[0] for r in suites if r[1] in inputs.approved}),
        "links": len(suites),
        "rust": Counter(t[1] for t in tests.values()),
        "service": {
            g: {key: len(v[key]) for key in ("initialFailures", "remainingFailures", "adaptedPasses")}
            for g, v in inputs.services.items()
        },
    }
    return inputs.publish(dest, tables, counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--pending",
        action="store_true",
        help="Allow a draft without final service, package or blank receipts",
    )
    args = parser.parse_args()
    report(args.out, args.pending)
