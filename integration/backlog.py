"""Reconcile the original 113 incomplete backend records with a fixed batch and independent evidence."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

from batch import BE, ROOT, git, read_pins, require, validate
from coverage_index import index, jsonlines, latest, table
from nonweb import service_rows
from observations import field
from service_lab import suite_names
from verify_matrix import expect

PREVIOUS = "6b5b15e3eadf78f50d22db33193b9fa8803dc87f"
WEB = "013b64c14359afa1ff67cc3f2345e66a95a7ade4"
SNAPSHOT = "339b9676386198d522acbab4985120d489947ff9"
COMPARISON = "docs/comparison/001/"
ACCEPTANCE = "docs/acceptance/001/"
REVIEW = COMPARISON + "backlog/review.tsv"
EXTRA = {"F21-140", "F21-141"}
VERSIONS = {f"F24-{n:03}" for n in (*range(5, 17), *range(18, 22))}
REGRESSION = "F24-004"
LEVELS = ("主路径", "局部", "缺口")
STATES = {"部分验证", "环境受限", "未测试", "未通过", "仅参考工程", "未测长稳"}
EVIDENCE = {
    "engineering-A.json",
    "engineering-B.json",
    "engineering-C.json",
    "engineering-D.json",
    "matrix.json",
    "original-package.json",
    "quality.json",
    "load.json",
    "native.json",
    "recovery-AC.json",
    "recovery-BD.json",
    "personal.json",
    "direct.json",
    "local-helpers.json",
}


def records(raw):
    return list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))


def by_key(rows, key):
    result = {r[key]: r for r in rows}
    require(len(rows) == len(result) and rows, "Repeated or empty " + key)
    return result


def queue(old):
    orders = [r["queue"]["order"] for r in old.values() if r["queue"]]
    require(sorted(orders) == list(range(1, 941)), "Invalid original queue")
    selected = {k for k, r in old.items() if r["queue"]}
    require(EXTRA <= old.keys() and not EXTRA & selected, "Supplemental queue mismatch")
    return selected | EXTRA


def groups(old, selected):
    pending = {k for k in selected if latest(old[k])["status"] != "已实现"}
    require(VERSIONS <= pending and REGRESSION in selected - pending, "Incorrect version boundary")
    return pending, pending - VERSIONS


def version_evidence(features, frontend, version_rows, summary, extra):
    rows = by_key(version_rows, "W")
    owner = {}
    history, counts = {}, {}
    for feature in sorted(VERSIONS | {REGRESSION}):
        names = field(features[feature]["生效W"])
        require(names, "No version interaction")
        for w in names:
            require(w in rows and w not in owner and rows[w]["本次F"] == feature, "Wrong version assignment")
            owner[w] = feature
        history[feature] = Counter(latest(frontend[w])["status"] for w in names)
        require(history[feature].keys() <= {"已验证通过", "部分验证"}, "Unknown old frontend state")
        counts[feature] = Counter(rows[w]["证据层级"] for w in names)
        require(counts[feature].keys() <= set(LEVELS), "Unknown version evidence")
    require(rows.keys() == owner.keys(), "Extra version interaction")
    combined = Counter(r["证据层级"] for r in rows.values())
    expect(summary, features=dict(counts), interactions=dict(combined))
    gaps = by_key(extra, "W")
    require(
        gaps.keys() == {w for w, r in rows.items() if r["证据层级"] == "缺口"}
        and all(row["页面证据"] and row["仍需区分"] for row in extra),
        "Wrong supplementary browser evidence",
    )
    return history, counts, sorted(gaps)


def combine(ids, features, prior, additions, attempts, tests):
    """Keep the 18 existing decisions, and require exactly one new review for each other ID."""
    old_ids = ids & prior.keys()
    require([r["F"] for r in additions] == sorted(ids - old_ids), "Reviews must partition the remaining F")
    result = by_key(additions, "F")
    result.update({k: prior[k].copy() for k in old_ids})
    passed = {r["固定源码"] for r in tests if r["Linux默认测试"] == "通过"}
    for feature, row in result.items():
        expect(row, 名称=features[feature]["名称"])
        require(
            None not in row
            and all(row.values())
            and row["结论"] in STATES
            and row["已核对范围"] != "—"
            and row["缺口或适用限制"] != "—",
            "Unclear verdict",
        )
        for key, values in (("C专项", attempts.keys()), ("Cargo定位", passed), ("其他证据", EVIDENCE)):
            refs = field(row[key])
            require(len(refs) == len(set(refs)) and set(refs) <= values, "Unknown or duplicate " + key)
        require(all(attempts[k][1] != "" for k in field(row["C专项"])), "Review unfinished service suite")
        if row["结论"] == "仅参考工程":
            require(row["C专项"] == row["Cargo定位"] == "—", "Reference-only row with Rust claim")
    return result


def static_note(row, report):
    expect(report, scope="static", runtime="not-run")
    require(
        len(report["checks"]) == 6 and all(v is True for v in report["checks"].values()),
        "Recheck installation template",
    )
    expect(row, 结论="未测试", 其他证据="—")
    row["其他证据"] = "local-helpers.json"
    row["已核对范围"] += "补查六组文本声明，保留未运行标记。"


def paired_attempts(reports, matrix, approved):
    require(reports.keys() == {"C", "D"}, "Require both independent short runs")
    result = {g: service_rows(reports[g], matrix, g, approved) for g in ("C", "D")}
    for key in ("run", "binarySha256"):
        require(reports["C"][key] != reports["D"][key], "Two groups cannot share a " + key)
    return result


def service_column(names, group):
    require(set(names) <= group.keys(), "Missing same-name service suite")
    return [f"{name} [{group[name][0]}] HTTP={group[name][1] or '—'}" for name in names]


def initial_results(report, notes):
    """Retain every initial failure, including suites outside the 97 reviewed features."""
    failures = {}
    for name in report["initialFailures"]:
        affected = sorted(k for k, row in notes.items() if name in field(row["C专项"]))
        failed = report["attempts"][name]
        failures[name] = dict(
            features=affected,
            history=[
                {key: item[key] for key in ("mode", "exit", "samples") if key in item} for item in failed
            ],
        )
    return dict(
        run=report["run"],
        binarySha256=report["binarySha256"],
        attempted=report["attempted"],
        initialSuccesses=report["attempted"] - len(failures),
        firstFailures=failures,
        remainingFailures=report["remainingFailures"],
    )


def build(pins, destination):
    validate(pins)
    inputs = {}

    def read(path):
        data = git(ROOT, "show", SNAPSHOT + ":" + path)
        inputs[path] = sha256(data).hexdigest()
        return data

    def data(name):
        return json.loads(read(ACCEPTANCE + name))

    def compare(name):
        return records(read(COMPARISON + name + ".tsv"))

    matrix = data("matrix.json")
    require({k: v["commit"] for k, v in matrix["branches"].items()} == pins, "Other matrix")
    for filename in sorted(EVIDENCE - {"matrix.json"}):
        receipt = data(filename)
        if filename.startswith("engineering-"):
            group = filename.removeprefix("engineering-")[0]
            expect(
                receipt,
                group=group,
                matrix=matrix["batch"],
                binarySha256=matrix["groups"][group]["binarySha256"],
            )
        elif filename == "original-package.json":
            expect(receipt, commit=pins["main"], dirty=False)
        else:
            expect(receipt, batch=matrix["batch"])
    features = by_key(compare("features"), "F")
    scoped = by_key(compare("nonweb/features"), "F")
    old = index(jsonlines(PREVIOUS, "docs/progress/backend.jsonl"), "prior backend")
    current = index(jsonlines(pins[BE], "docs/progress/backend.jsonl"), "backend")
    front = index(jsonlines(WEB, "docs/progress/frontend.jsonl"), "prior frontend")
    selected = queue(old)
    pending, remaining = groups(old, selected)
    require(old.keys() == current.keys() == features.keys() and len(old) == 1442, "Different feature scope")
    before = Counter(latest(old[k])["status"] for k in selected)
    require(
        before == {"已实现": 829, "部分实现": 21, "未实现": 79, "占位实现": 13}, "Review historical counts"
    )
    require(len(remaining) == 97 and remaining <= scoped.keys(), "Wrong non-version set")
    for k in pending | {REGRESSION}:
        entry = latest(current[k])
        expect(features[k], Rust记录=entry["status"], 来源提交=entry["commit"])
        if k in remaining:
            expect(features[k], 生效W="—")
            expect(
                scoped[k],
                名称=features[k]["名称"],
                Rust台账状态=entry["status"],
                Rust来源提交=entry["commit"],
            )

    version_summary = json.loads(read(COMPARISON + "versions/summary.json"))
    expect(version_summary, batch=matrix["batch"], main=pins["main"], scriptsCommit=pins[BE])
    history, counts, supplemented = version_evidence(
        features,
        front,
        compare("versions/interactions"),
        version_summary,
        compare("versions/extra/gap-links"),
    )
    require(
        inputs[COMPARISON + "versions/interactions.tsv"] == version_summary["interactionsSha256"],
        "Changed version rows",
    )
    web_history = sum((history[k] for k in VERSIONS), Counter())
    require(
        web_history == {"已验证通过": 53, "部分验证": 60} and sum(history[REGRESSION].values()) == 7,
        "Wrong historical W",
    )

    reports = {g: data(f"service-{g}.json") for g in ("C", "D")}
    attempts = paired_attempts(reports, matrix, suite_names(pins))
    existing = by_key(compare("nonweb/review"), "F")
    path = ROOT / REVIEW
    require(path == path.resolve(), "Linked review")
    raw = path.read_bytes()
    inputs[REVIEW] = sha256(raw).hexdigest()
    notes = combine(remaining, features, existing, records(raw), attempts["C"], compare("nonweb/rust"))
    static_note(notes["F24-079"], data("local-helpers.json")["features"]["F24-079"])
    nonweb = json.loads(read(COMPARISON + "nonweb/summary.json"))
    expect(nonweb, batch=matrix["batch"], backend=pins[BE], features=len(scoped), gaps=len(existing))
    for name in ("legacy.md", "nonweb/suites.tsv", "units/python.tsv"):
        read(COMPARISON + name)
    require(
        all(inputs[key] == value for key, value in nonweb["inputs"].items() if key in inputs),
        "Evidence changed since no-W review",
    )
    for k in remaining:
        if k in existing:
            expect(scoped[k], 人工复核=notes[k]["结论"])
        else:
            require(
                field(scoped[k]["参考工程通过U"]) or field(scoped[k]["参考工程补查行"]), "Missing reference"
            )
        if field(scoped[k]["主线补测失败"]):
            require(notes[k]["结论"] == "未通过", "Missing supplemental failure")

    def identity(k):
        original, actual = latest(old[k]), latest(current[k])
        return [
            k,
            features[k]["名称"],
            str(old[k]["queue"]["order"]),
            original["status"],
            original["commit"],
            actual["status"],
            actual["commit"],
        ]

    def evidence(k):
        base, note = scoped[k], notes[k]
        names = field(note["C专项"])
        return [
            *identity(k),
            base["主责操作"],
            base["主线验收条件"],
            base["参考工程通过U"],
            base["参考工程补查行"],
            base["参考工程跳过U"],
            base["主线补测通过"],
            base["主线补测失败"],
            base["台账指向短测"],
            base["台账指向其他脚本"],
            service_column(names, attempts["C"]),
            service_column(names, attempts["D"]),
            note["Cargo定位"],
            note["其他证据"],
            "nonweb" if k in existing else "backlog",
            note["结论"],
            note["已核对范围"],
            note["缺口或适用限制"],
        ]

    header = "F 名称 旧队列顺序 旧Rust状态 旧来源提交 本批Rust状态 本批来源提交 "
    destination.mkdir(mode=0o700)
    table(
        destination / "features.tsv",
        header + "主责操作 主线验收条件 参考工程通过U 参考工程补查行 参考工程跳过U 主线补测通过 主线补测失败 "
        "台账指向短测 台账指向其他脚本 审读C专项与采样 同名D专项与采样 Cargo定位 其他证据 复核表 联调范围 已核对范围 缺口或适用限制",
        [evidence(k) for k in sorted(remaining)],
    )
    table(
        destination / "versions.tsv",
        header + "范围 旧前端通过W 旧前端部分W 本批主路径W 本批局部W 本批缺口W 页面补查的缺口编号 生效W",
        [
            [
                *identity(k),
                "旧待核" if k in pending else "另加回归",
                str(history[k]["已验证通过"]),
                str(history[k]["部分验证"]),
                *(str(counts[k][key]) for key in LEVELS),
                [w for w in supplemented if w in field(features[k]["生效W"])],
                features[k]["生效W"],
            ]
            for k in sorted(history)
        ],
    )

    def transitions(ids):
        return dict(
            features=len(ids),
            previous=Counter(latest(old[k])["status"] for k in ids),
            batch=Counter(latest(current[k])["status"] for k in ids),
        )

    report = dict(
        batch=matrix["batch"],
        previousBackend=PREVIOUS,
        previousFrontend=WEB,
        backend=pins[BE],
        snapshot=SNAPSHOT,
        inputs=inputs,
        queue=before,
        pending=len(pending),
        service=transitions(remaining)
        | dict(
            existingReviews=len(remaining & existing.keys()),
            evidence=Counter(r["结论"] for r in notes.values()),
            ledgerLinks=sum(bool(field(scoped[k]["台账指向短测"])) for k in remaining),
            reviewedLinks=sum(bool(field(r["C专项"])) for r in notes.values()),
            suites=sorted({s for r in notes.values() for s in field(r["C专项"])}),
            cargo=sum(bool(field(r["Cargo定位"])) for r in notes.values()),
            groups={g: initial_results(reports[g], notes) for g in ("C", "D")},
        ),
        versions=transitions(VERSIONS)
        | dict(
            priorInteractions=web_history,
            additional=history[REGRESSION],
            batchInteractions=version_summary["interactions"],
            browserSupplement=len(supplemented),
        ),
    )
    with (destination / "summary.json").open("x", encoding="utf-8") as stream:
        print(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), file=stream)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    report = build(read_pins(args.pins), args.destination)
    print(report["pending"], report["service"]["features"], report["service"]["evidence"])
