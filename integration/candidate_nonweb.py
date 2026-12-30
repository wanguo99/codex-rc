"""010 non-page applicability, historical exclusions and evidence for every mainline F."""

import argparse
from collections import Counter
from itertools import product
from pathlib import Path

from batch import BE, INT, ROOT, git, require
from browser_matrix import verdict
import candidate_contract_links
from candidate_methods import BOOK, COMPARISON, PINS, PIN_FILE, TOOLS
from candidate_review_inputs import Inputs, approved
import candidate_units
from coverage_index import index, jsonlines, latest
from nonweb_review_notes import REVIEW
from observations import field
from scripts.build.common import digest
from verify_matrix import checked, expect

SAME_BUILD = {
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
}
BLANK = "04fbe4a8d4e2518f5b1f435ac73da3bc9dcb79908200464f7937e17d58b08c37"
REPEAT = "07cd0171eed076bcf801474431653c7319c74a2f35510f5aa9e1def9cf98eafe"
B_THIRD = "370618eb936624b81a49050bd7ad7f46773c02ada882ca295f12d214aaa7ed1c"
INTERLEAVED = (
    "preferences::prompts::tests::validate_before_comparing_the_revision_and_count_trimmed_characters"
)


def first_blank(inputs):
    approved(inputs, "blank.jsonl", BLANK)
    rows = inputs.lines("blank")
    failures = [r for r in rows if verdict(r, inputs.matrix) != "通过"]
    require(
        len(rows) == 72
        and len(failures) == 4
        and {(r["group"], r["engine"], r["view"]) for r in failures}
        == set(product("AB", ["webkit"], ["desktop", "touch"])),
        "Review the new blank scope",
    )
    for row in failures:
        expect(row, case="blank-immediate", failure="FE3.account.scope", exit=1)
        require(
            {"F16-011.retry", "F16-011.send", "F16-011.read"} <= set(row["checks"]),
            "Review earlier assertions",
        )
    return rows


def blank_repeat(inputs):
    first = first_blank(inputs)
    name = "blank-repeat.jsonl"
    if not (BOOK / name).is_file() and inputs.pending:
        inputs.missing.append(name)
        return
    approved(inputs, name, REPEAT)
    retest = inputs.retests("blank", first, "blank-repeat")
    require(
        not retest["repeat"] and len(retest["compared"]) == 4 and len(retest["extra"]) == 4,
        "Changed blank retest attribution",
    )
    remaining = set(product("AB", ("clients", "blank-immediate"), ["webkit"], ["desktop", "touch"]))
    rows = []
    for r in inputs.lines("blank-repeat"):
        key = tuple(r[k] for k in ("group", "case", "engine", "view"))
        require(key in remaining, "Wrong or repeated blank retest")
        remaining.remove(key)
        if r["case"] == "clients":
            expect(r, passed=True, exit=0)
        else:
            expect(r, passed=False, exit=1, failure="FE3.account.scope")
            require(
                {"F16-011.retry", "F16-011.send", "F16-011.read"} <= set(r["checks"]),
                "Review changed scope after retest",
            )
        rows.append([*key, verdict(r, inputs.matrix), r.get("failure", ""), r.get("checks", [])])
    require(not remaining, "Missing blank retest")
    inputs.add("blank-repeat", "组合 场景 内核 视图 结果 停止位置 已达断言", rows)


def b_records(first, repeat, third, matrix):
    """The original U index uses only separateBackend. Check the later complete run independently."""
    source = candidate_units.resumed_backend(first)
    candidate_units.repeated_b(repeat, first, matrix)
    proof = matrix["groups"]["B"]
    expect(
        third,
        group="B",
        matrix=matrix["batch"],
        sameBinary=True,
        **{
            k: proof[k]
            for k in (
                "binaryBytes",
                "binarySha256",
                "frontendFiles",
                "frontendSha256",
                "image",
                "baseImage",
                "cacheKey",
                "profile",
            )
        },
    )
    for key in ("run", "batch", "snapshot"):
        require(len({d[key] for d in (first, repeat, source, third)}) == 4, "Different B attempts required")
    require(
        third["run"] not in {g["run"] for g in matrix["groups"].values()}, "Engineering must have its own run"
    )
    suites = third["suites"]
    require(
        set(suites) == {"framework", "contract", "integration", "frontend", "backend"}
        and all(
            s["status"] == "verified" and not s.get("exit") and not s.get("notRun") for s in suites.values()
        ),
        "B third run incomplete",
    )
    web = suites["frontend"]
    expect(web["tap"]["fe13"], tests=375, fail=0, skipped=0, cancelled=0, todo=0, **{"pass": 375})
    require(
        {"browser.log", "workspace-domains.tap", "fe13.tap"} <= web["reports"].keys()
        and set(suites["backend"]["reports"]) == {"python-tests.json", "audit.json"}
        and suites["backend"]["python"] == source["python"],
        "Incomplete B reports or different module counts",
    )
    records = []
    for n, (name, r, sha, issue) in enumerate(
        (
            ("首轮", first, candidate_units.B_HASH, "INT-056"),
            ("第二轮", repeat, candidate_units.B_REPEAT, "INT-057"),
            ("第三轮", third, B_THIRD, ""),
            ("独立后端", source, candidate_units.B_HASH, ""),
        ),
        1,
    ):
        suite = r.get("suites", {})
        frontend = suite.get("frontend", {})
        phase = suite["backend"] if suite else source
        py = phase.get("python", {})
        fe = frontend.get("tap", {}).get("fe13", {})
        records.append(
            [
                name,
                r["run"],
                r["batch"],
                r["snapshot"],
                r["frontendSha256"],
                r.get("binarySha256", ""),
                frontend.get("status", ""),
                frontend.get("exit", ""),
                fe.get("tests", ""),
                fe.get("pass", ""),
                [str(k) for k in fe.get("failedTests", [])],
                frontend.get("notRun", []),
                phase["status"],
                py.get("tests", ""),
                py.get("skipped", ""),
                "是" if n == 4 else "否",
                issue,
                sha,
            ]
        )
    return records


def engineering(inputs):
    """Check the original engineering stream, separate B resumption and matching quality report."""
    runs = inputs.read("quality")["runs"]
    records = b_records(
        checked(approved(inputs, "engineering-B.json", candidate_units.B_HASH)),
        checked(approved(inputs, "engineering-B-repeat.json", candidate_units.B_REPEAT)),
        checked(approved(inputs, "engineering-B-third.json", B_THIRD)),
        inputs.matrix,
    )
    inputs.add(
        "engineering-B",
        "类别 运行号 批次 快照 Web摘要 程序摘要 前端 前端失败退出 FE13总数 FE13通过 首败编号 未执行步骤 后端 Python计数 Python跳过 U表来源 问题 回执摘要",
        records,
    )
    _, hashes = candidate_units.values(BOOK, inputs.matrix)
    for g, proof in inputs.groups.items():
        path = inputs.bind(BOOK / f"engineering-{g}.json")
        item = checked(path)
        expect(runs[g], receipt=hashes[path.name], run=item["run"], web=proof["frontendSha256"])
        for name in ("contract", "framework", "frontend", "integration", "backend"):
            if g == "B" and name in ("frontend", "backend"):
                candidate_units.resumed_backend(item)
            elif g in "CD" and name == "backend":
                expect(item["suites"][name], status="incomplete", exit=2)
            else:
                expect(item["suites"][name], status="verified")
    return runs


def rust_runs(inputs, runs, tests):
    """Keep a reported interleaving attached to the original test and the correct stream."""
    inputs.bind(TOOLS / "native_results.py")
    data = inputs.read("native")
    by_run = {r["run"]: r for r in data["cargo"]}
    output = []
    for group in "CD":
        meta = runs[group]
        row = expect(by_run[meta["run"]], log=meta["log"])
        split = row.get("interleavedSlowRead", [])
        require(
            split == ([INTERLEAVED] if group == "D" else [])
            and all(tests[name][1] == "通过" for name in split),
            "Review Cargo interleaving",
        )
        output.append(
            [
                group,
                row["run"],
                row["log"],
                row["passed"],
                row["ignored"],
                row["passedNamesSha256"],
                split,
                [tests[name][0] for name in split],
            ]
        )
    inputs.add(
        "rust-runs",
        "组别 工程运行号 日志摘要 通过 默认跳过 通过名称摘要 慢读日志分隔的测试名 源码位置",
        output,
    )
    return tests


def independent_package(inputs):
    missing = [
        name
        for name in ("original-package.json", "original-members.json", "original-review.json")
        if not (BOOK / name).is_file()
    ]
    if missing:
        require(inputs.pending, "Await new original package measurements")
        inputs.missing.extend(missing)
        return None
    path = inputs.bind(BOOK / "original-package.json")
    review = checked(inputs.bind(BOOK / "original-review.json"))
    baseline = checked(inputs.bind(BOOK.parent / "001/original-package.json"))
    data = expect(
        checked(path),
        commit=PINS["main"],
        dirty=False,
        mode="package",
        profile="config-origin-backend-origin-frontend",
        files=221,
        retained=46,
        verifiedPublicFiles=351,
    )
    require(
        data["run"] != baseline["run"] and data["run"] not in {r["run"] for r in inputs.groups.values()},
        "New independent build required",
    )
    expect(review, newBuild=True, releaseApproved=False, originalRecordSha256=digest(path), package=data)
    import candidate_package

    for script in ("candidate_package", "package_review"):
        inputs.bind(TOOLS / (script + ".py"))
    require(
        review == candidate_package.report(),
        "The original package must match this candidate and B resumption",
    )
    package_archives(inputs, baseline, data)
    current = expect(
        review["matrices"]["010"],
        batch=inputs.matrix["batch"],
        matrix=digest(BOOK / "matrix.json"),
        versions=inputs.matrix["versions"],
    )
    for g, proof in inputs.groups.items():
        row = expect(
            current["groups"][g],
            run=proof["run"],
            binarySha256=proof["binarySha256"],
            frontendSha256=proof["frontendSha256"],
        )
        expect(row["engineering"], sha256=digest(BOOK / f"engineering-{g}.json"))
    return data


def package_archives(inputs, previous, current):
    from candidate_package import MEMBERS, different

    path = approved(
        inputs, "original-members.json", "e9d5221afbea5adef9058aab0b6a9987268765fa71f9775ff1c21b75c8730267"
    )
    source = expect(checked(path), changedEvidence={"coldRunSeconds": [5.883, 4.863]})
    for label, receipt in (("first", previous), ("second", current)):
        bundle = expect(
            source[label], run=receipt["run"], archive=receipt["archiveSha256"], bytes=receipt["archiveSize"]
        )
        require(set(bundle["members"]) == set(MEMBERS), "Unexpected original package member")
        expect(bundle["members"]["codex-rc"], sha256=receipt["binarySha256"])
    require(
        current["binarySha256"] == previous["binarySha256"]
        and current["archiveSha256"] != previous["archiveSha256"],
        "Review clean package equality",
    )
    for name in MEMBERS:
        delta = different(source["first"]["members"][name], source["second"]["members"][name])
        require(
            delta
            == source["memberChanges"][name]
            == (["mtime", "sha256"] if name in MEMBERS[-2:] else ["mtime"]),
            "Reassess release metadata and executable",
        )


def current_notes(package):
    """Use the rechecked scope and limits. The checks and counts use only this batch's inputs."""
    rows = []
    for line in REVIEW.splitlines():
        f, state, suite, locations, refs, scope, limit = line.split("|")
        files = [] if refs == "-" else refs.split()
        if "direct" in files:
            files.append("direct-repeat")
        if f == "F19-007":
            files.append("model-attempts")
            scope = "H065 与 H097 正常及回环符合。四组空名称各保留一项，单文件与主线方法两轮均失败"
        if f == "F24-138":
            scope = "A/C 资源 221 个，B/D 资源 281 个，预算另核"
        if f == "F24-058":
            limit = "多来源包与旧断言的结果分列，适配后执行不能替代原版声明"
        if f in {"F24-103", "F24-104", "F24-107"}:
            files.extend(["engineering-B-repeat", "engineering-B-third"])
            if "engineering-B" not in files:
                files.append("engineering-B")
        if f == "F24-103":
            scope = "A 五套完整。B 首轮 FE13 第 319 项失败，第二轮在共享登录退出时失败，两次未启动后端。第三轮五套通过。独立 Python 续测另列。C/D 后端审计各退出 2"
            limit = "保留首轮 INT-056、第二轮 INT-057 和 C/D 可信审计 INT-018。B 第三轮完成不能说明稳定"
        if f == "F24-107":
            scope = "A 工程与 B 第三轮前端检查完成。B 前两轮未执行浏览器回执。服务侧专项单列"
        if f in {"F11-002", "F11-006"}:
            limit += "。A/B WebKit 双视图的 blank-immediate 首轮与复测均止于 FE3.account.scope"
        if f == "F24-111":
            scope = "平台打包专项，各次原始与适配退出状态见两组专项列"
        if package and f in SAME_BUILD:
            files += ["original-package", "original-members", "original-review"]
            if f == "F24-099":
                state = "部分验证"
                scope = f"本次主线独立打包保留 {package['retained']} 个旧资源，核对 {package['verifiedPublicFiles']} 个公开文件"
                limit = "仅主线独立包。各组合跨版本延迟加载和程序升级回退仍须单列"
        rows.append("|".join((f, state, suite, locations, " ".join(files) or "-", scope, limit)))
    return "\n".join(rows)


def all_features(inputs, entries, units):
    """Keep the no-W split distinct from the BE inventory flag and from Python test outcomes."""
    baseline = index(jsonlines(PINS[BE], "docs/progress/backend.jsonl"), "backend")
    data = []
    for row in entries:
        f = row["F"]
        now = latest(baseline[f])
        expect(row, Rust记录=now["status"], 来源提交=now["commit"])
        refs = units[f]
        has_web = bool(field(row["生效W"]))
        data.append(
            [
                f,
                row["名称"],
                row["验收入口"],
                "关联W" if has_web else "无直接W",
                row["生效W"],
                row["主责操作"],
                refs["通过"],
                refs["补查"],
                refs["跳过"],
                refs["仅历史名称"],
                row["Rust记录"],
                row["来源提交"],
                "legacy.tsv" if now["status"] == "不适用" else "",
                "features.tsv" if not has_web else "",
            ]
        )
    require(
        len(data) == len({r[0] for r in data}) == len(baseline) == 1442
        and Counter(r[3] for r in data) == {"关联W": 942, "无直接W": 500}
        and sum(bool(r[-2]) for r in data) == 18,
        "Review F scope",
    )
    inputs.add(
        "all-features",
        "F 名称 验收入口 分类 生效W 主责操作 通过U 补查行 跳过U 仅历史名称 Rust台账 来源提交 历史适用性 非页面核对",
        data,
    )


def report(out, pending=False):
    inputs = Inputs(pending)
    for driver in ("nonweb_review", "nonweb_review_notes", "candidate_nonweb"):
        inputs.bind(TOOLS / (driver + ".py"))
    require(
        (TOOLS / "nonweb_review_notes.py").read_bytes()
        == git(ROOT, "show", PINS[INT] + ":integration/nonweb_review_notes.py"),
        "Review source and scope changes",
    )
    blank_repeat(inputs)
    driver = candidate_units.separate("nonweb_review")
    driver.SOURCE, driver.INDEX, driver.PINS = BOOK, COMPARISON, PIN_FILE
    driver.Inputs = lambda draft: inputs
    driver.unit_report = candidate_units.report
    driver.engineering = engineering
    rust = driver.rust
    driver.rust = lambda i, runs: rust_runs(i, runs, rust(i, runs))
    driver.package = independent_package
    checked_review = driver.checked_review

    def assessed(i, gaps, tests, direct, blank, package):
        # 010 builds its own package. The old rechecked flag specifically assigns
        # F24-099 to a reinspection of the historical 001 package.
        driver.REVIEW = current_notes(package)
        result = checked_review(i, gaps, tests, direct, blank, rechecked=False)
        if "blank-repeat" in i.extra_tables:
            for row in result[0]:
                if row[0] in {"F11-002", "F11-006"}:
                    require("blank.jsonl" in row[6], "Missing original browser suite")
                    row[6].append("blank-repeat.jsonl")
        return result

    driver.checked_review = assessed
    immutable = driver.immutable_indexes

    def verified(i, parent):
        entries, units = immutable(i, parent)
        summary = checked(COMPARISON / "units/summary.json")
        require(
            digest(i.bind(COMPARISON / "units/reference-Y.tsv"))
            == summary["candidate"]["independent"]["table"],
            "Y table changed",
        )
        all_features(i, entries, units)
        if i.pending and not (COMPARISON / "protocols/summary.json").is_file():
            i.missing.append("protocols/summary.json")
        else:
            candidate_contract_links.links(i, entries)
        return entries, units

    driver.immutable_indexes = verified
    require(
        [r["frontendFiles"] for _, r in sorted(inputs.groups.items())] == [221, 281, 221, 281],
        "Review F24-138",
    )
    return driver.report(out, pending)


def preliminary():
    """Inspect only available evidence. No inherited or placeholder outcomes are published."""
    inputs = Inputs(True)
    blank_repeat(inputs)
    driver = candidate_units.separate("nonweb_review")
    driver.SOURCE = BOOK
    driver.supporting(inputs)
    blank = driver.blanks(inputs)
    building = [f"engineering-{g}.json" for g in "ABCD"]
    b = checked(inputs.bind(BOOK / "engineering-B.json"))
    candidate_units.resumed_backend(b)
    candidate_units.repeated_b(
        checked(approved(inputs, "engineering-B-repeat.json", candidate_units.B_REPEAT)), b, inputs.matrix
    )
    for name in [*building, "quality.json", "native.json"]:
        if not (BOOK / name).is_file():
            inputs.missing.append(name)
    if not any(name in inputs.missing for name in building):
        candidate_units.values(BOOK, inputs.matrix)
        if "quality.json" not in inputs.missing and "native.json" not in inputs.missing:
            runs = engineering(inputs)
            rust_runs(inputs, runs, driver.rust(inputs, runs))
    independent_package(inputs)
    for name in ("units/summary.json", "units/reference-Y.tsv", "protocols/summary.json"):
        if not (COMPARISON / name).is_file():
            inputs.missing.append(name)
    print(
        {
            "features": inputs.ledger["features"],
            "blank": len(blank),
            "blank-repeat": len(inputs.extra_tables.get("blank-repeat", ("", []))[1]),
            "awaiting": inputs.missing,
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--pending", action="store_true", help="Private service or package draft only")
    args = parser.parse_args()
    if args.output:
        report(args.output.absolute(), args.pending)
    else:
        preliminary()
