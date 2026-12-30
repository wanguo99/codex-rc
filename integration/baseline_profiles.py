"""Count group A browser observations without inferring chronology from filenames."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from batch import ROOT, git, read_pins, require
import browser_matrix
from candidate_series import CANDIDATES
from coverage_index import table
from observations import JOINT, JOINT_SCOPE, ORIGINAL, SUITES, inputs_for, verdict
from rollup import identity
from scripts.build.common import digest

# The 001 report contains the digest of each of its top-level browser files.
SNAPSHOT = "bb682a92e29bf71eda6c428d91a1e51dfabe31c8"
PAIR_REPORT = "docs/comparison/001/pairs/summary.json"
PAIR_DIGEST = "4a92a50fcf73198809a0167953de558c20d63067eab066658cd14879432a8f3a"
ENGINES = {"chromium": "158.0.8127.18", "webkit": "27.2", "firefox": "159.0"}
FULL = {"001": ORIGINAL, "007": JOINT, "010": CANDIDATES["010"][0]}
# Only explicit descriptions identify an original or a supplementary observation.
# A Git introduction commit establishes provenance, never execution order.
ROLES = {
    "core": ("首轮", "docs/progress/integration.md:58"),
    "ranks": ("首轮", "docs/acceptance/001/priority.md:24"),
    "ranks-explain": ("附加诊断", "docs/acceptance/001/priority.md:34"),
    "blank-other": ("首轮", "docs/acceptance/001/blank.md:27-31"),
    "blank-ACD-repeat": ("附加复测", "docs/acceptance/001/blank.md:28-31"),
    "prompt-both": ("首轮", "docs/acceptance/001/prompts.md:24"),
    "prompt-again": ("附加复测", "docs/acceptance/001/prompts.md:24"),
    "retention": ("首轮", "docs/acceptance/001/priority.md:17"),
    "recheck-retention": ("附加复测", "docs/acceptance/001/browser-gaps.md:28"),
    "recheck-resize": ("附加复测", "docs/acceptance/001/browser-gaps.md:20"),
    "details": ("附加诊断", "docs/issues/README.md:44-53"),
    "prompt-detail": ("附加诊断", "docs/issues/README.md:51"),
    "goal-clauses": ("附加诊断", "docs/acceptance/001/browser-gaps.md:15-22"),
}
HEADER = "来源 原行 类型 场景 内核 视口 浏览器版本 记录类别 依据 结果 退出码 失败标签 检查数 资源已核"
REPEATS = "场景 内核 视口 次数 通过 未通过 结果并存 分类或标签不同 有依据的首轮 附加诊断或复测 先后未核实"


def old_sources(inputs, sources):
    raw = git(ROOT, "show", f"{SNAPSHOT}:{PAIR_REPORT}")
    require(
        sha256(raw).hexdigest() == PAIR_DIGEST and json.loads(raw)["inputs"] == inputs,
        "Changed 001 source list or receipts",
    )
    log = git(
        ROOT,
        "log",
        "--diff-filter=A",
        "--format=:%H",
        "--name-only",
        SNAPSHOT,
        "--",
        "docs/acceptance/001/*.jsonl",
    )
    introductions = {}
    for line in log.decode().splitlines():
        if line.startswith(":"):
            commit = line[1:]
        elif line:
            name = Path(line).name
            if name in sources:
                require(
                    name not in introductions
                    and sha256(git(ROOT, "show", f"{commit}:{line}")).hexdigest() == inputs[name],
                    "Different first published receipt",
                )
                introductions[name] = commit
    require(introductions.keys() == sources, "No publication commit")
    return introductions


def joint_scope():
    entries = {name: sorted(suite.scope()) for name, suite in SUITES.items()}
    require(
        sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest() == JOINT_SCOPE,
        "Review changed 007 suites",
    )
    return {name + ".jsonl": set(keys) for name, keys in entries.items()}


def role(number, file, case, repeated, scope):
    if number in ("007", "010"):
        if file in scope:
            return "正式首轮", "integration/joint.py:41-128"
        return "附加", f"未列入 {number} 正式输入"
    if case == "clients":
        return "独立先导", "各文件单列"
    if (file == "retention.jsonl" and case != "retention") or (
        not repeated and file in {"blank-other.jsonl", "prompt-both.jsonl"}
    ):
        return "单次收录", "本批仅见一次"
    if file == "other.jsonl" and case == "uploads" and repeated:
        return "首轮", "docs/acceptance/001/browser-gaps.md:20"
    if file.removesuffix(".jsonl") in ROLES:
        return ROLES[file.removesuffix(".jsonl")]
    return ("先后未核实", "同名输入无明确时序") if repeated else ("单次收录", "本批仅见一次")


def collect(number, files, matrix):
    require(
        number in FULL and matrix["batch"] == FULL[number],
        "Different batch",
    )
    scope = joint_scope() if number in ("007", "010") else {}
    required = {f for f, entries in scope.items() if any(key[0] == "A" for key in entries)}
    found, rows = set(), []
    for file, records in files:
        require(file not in found, "Repeated source")
        found.add(file)
        seen = set()
        for i, row in enumerate(records, 1):
            state = verdict(row, matrix)
            key = identity(row)
            require(key not in seen, "Duplicate profile within a file")
            seen.add(key)
            group, case, engine, view = key
            version = row.get("browser")
            require(
                version == ENGINES[engine] or (version is None and not row["passed"]),
                "Different or missing browser version",
            )
            if group == "A":
                rows.append((file, i, (case, engine, view), version, state, row))
        require(seen and (file not in scope or seen == scope[file]), f"Wrong published scope of {file}")
    if number in ("007", "010"):
        require(
            len(required) == 38 and len(scope) == 43 and required <= found,
            "Missing A suites: " + " ".join(sorted(required - found)),
        )
        require(sum(f in required for f, *_ in rows) == 1069, "Wrong primary A count")
    return rows, scope


def totals(rows):
    pilots, cases = Counter(), Counter()
    for entry in rows:
        (pilots if entry[2][0] == "clients" else cases)[entry[4]] += 1
    return dict(
        rows=len(rows),
        controlRows=sum(pilots.values()),
        businessRows=sum(cases.values()),
        controls=pilots,
        business=cases,
    )


def count_profiles(rows):
    outcomes = defaultdict(list)
    for file, i, key, _, state, row in rows:
        if key[0] != "clients":
            outcomes[key].append((file, i, state, row.get("failure", "")))
    return outcomes


def repeated_profiles(number, outcomes, scope):
    """Keep failed and successful attempts including failures with a different assertion label."""
    repeated = []
    for key, values in sorted(outcomes.items()):
        size = len(values)
        if size < 2:
            continue
        passed = sum(state == "通过" for _, _, state, _ in values)
        different = len({(state, label) for _, _, state, label in values}) > 1
        refs = [[], [], []]
        for name, i, state, _ in sorted(values):
            label, _ = role(number, name, key[0], True, scope)
            bucket = 0 if label.endswith("首轮") else 1 if label.startswith("附加") else 2
            refs[bucket].append(f"{name}:{i}={state}")
        repeated.append(
            [
                *key,
                str(size),
                str(passed),
                str(size - passed),
                "是" if 0 < passed < size else "否",
                "是" if different else "否",
                *refs,
            ]
        )
    return repeated


def distinct(outcomes):
    states = [{v[2] == "通过" for v in entries} for entries in outcomes.values()]
    return dict(
        profiles=len(states),
        cases=len({case for case, _, _ in outcomes}),
        allPassed=states.count({True}),
        allFailed=states.count({False}),
        mixed=states.count({True, False}),
        repeated=sum(len(items) > 1 for items in outcomes.values()),
    )


def report(number, folder):
    pins = read_pins(ROOT / f"integration/batches/{number}.json")
    matrix, _ = inputs_for(folder, pins)
    require(digest(folder / "versions.json") == matrix["versions"], "Different version manifest")
    inputs = {"matrix.json": digest(folder / "matrix.json")}
    rows, scope = collect(number, browser_matrix.read(folder, inputs), matrix)
    counts = Counter(entry[0] for entry in rows)
    outcomes = count_profiles(rows)
    summary = dict(
        number=number,
        group="A",
        batch=matrix["batch"],
        pins=pins,
        versions=matrix["versions"],
        matrix=inputs["matrix.json"],
        build=matrix["groups"]["A"],
        observed=totals(rows),
        unique=distinct(outcomes),
        engines=ENGINES,
    )
    if number == "001":
        require(
            len(counts) == 51
            and len(rows) == 987
            and len(outcomes) == 818
            and sum(entry[2][0] == "clients" for entry in rows) == 134,
            "Changed A profiles",
        )
        summary["snapshot"] = SNAPSHOT
        summary["firstPublished"] = old_sources(inputs, counts.keys())
    else:
        primary = [entry for entry in rows if entry[0] in scope]
        additions = [entry for entry in rows if entry[0] not in scope]
        require(
            len(count_profiles(primary)) == 923 and totals(primary)["controlRows"] == 146,
            "Wrong split between controls and primary business profiles",
        )
        summary.update(
            scope=JOINT_SCOPE,
            primary=totals(primary),
            additional=totals(additions),
            primaryFiles=sorted({entry[0] for entry in primary}),
            additionalFiles=sorted({entry[0] for entry in additions}),
            primaryUnique=distinct(count_profiles(primary)),
        )
    summary["sources"] = {f: dict(sha256=inputs[f], rows=size) for f, size in counts.items()}
    # Stable lookup order only. Neither line number nor Git chronology dates an execution.
    profiles, labels = [], Counter()
    for f, i, key, version, state, row in sorted(rows, key=lambda entry: (entry[2], entry[0], entry[1])):
        case, engine, view = key
        lane = "先导" if case == "clients" else "业务"
        label, source = role(number, f, case, len(outcomes.get(key, ())) > 1, scope)
        labels[label] += 1
        profiles.append(
            [
                f,
                str(i),
                lane,
                case,
                engine,
                view,
                version or "未核实",
                label,
                source,
                state,
                str(row["exit"]),
                row.get("failure", ""),
                str(len(row["checks"])),
                "是" if row["assets"] else "否",
            ]
        )
    summary["roles"] = labels
    return summary, profiles, repeated_profiles(number, outcomes, scope)


def run(number, output):
    folder = ROOT / "docs/acceptance" / number
    dest = output.absolute()
    require(
        dest == dest.resolve() and not dest.exists() and not dest.is_relative_to(ROOT / "docs/acceptance"),
        "Choose a new output directory outside the input evidence",
    )
    summary, profiles, repeated = report(number, folder)
    dest.mkdir()
    table(dest / "profiles.tsv", HEADER, profiles)
    table(dest / "repeated.tsv", REPEATS, repeated)
    summary["tables"] = {name: digest(dest / name) for name in ("profiles.tsv", "repeated.tsv")}
    with (dest / "summary.json").open("x", encoding="utf-8") as stream:
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True), file=stream)
    print(
        json.dumps(
            {
                k: summary[k]
                for k in ("number", "observed", "unique", "primary", "additional")
                if k in summary
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", choices=tuple(FULL))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.number, args.output)
