"""Join four same-batch product indexes. No automatic product pass or fault attribution."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path

from baseline_scope import SCOPES, classify_f, classify_w
from batch import require
from coverage_index import cell, table
from group_scope_inputs import ARCHIVE_FIELDS, BATCHES, GROUPS, read_inputs
from observations import field, refs
from scripts.build.common import digest

BROWSER = ("联调观察", "联调中止标签")
ARCHIVE = ("归档检查", "条件或负例", "归档间接", "归档首轮失败关联", "归档末轮失败关联")
PYTHON = ("通过", "跳过", "仅历史名称", "独立脚本")
PAIRS = ["".join(p) for p in combinations(GROUPS, 2)] + [GROUPS]
UNIT_FIELDS = " ".join("AB参考" + k for k in PYTHON)
W_FIELDS = (
    "W 名称 定义行 索引行 归属F "
    + " ".join(f"{g}实测状态 {g}依据" for g in GROUPS)
    + " "
    + " ".join(BROWSER + ARCHIVE)
    + " A模拟 B模拟 "
    + UNIT_FIELDS
)
F_FIELDS = (
    "F 名称 定义行 索引行 验收入口 生效W数 "
    + " ".join(f"{g}直接状态 {g}有观察W" for g in GROUPS)
    + " "
    + " ".join(BROWSER)
    + " A模拟直接W B模拟直接W "
    + UNIT_FIELDS
)
OLD_FIELDS = "W 名称 定义行 索引行 后继 后继行"


def matched(code, groups, key, pointers):
    """A physical profile can show different labels for its different groups."""
    linked = defaultdict(set)
    for g in GROUPS:
        for n in field(groups[g][code][key]):
            require((g, n) in pointers, "Unresolved scenario or archive line")
            linked[pointers[g, n]].add(g)
    return {n: "".join(sorted(gs)) for n, gs in sorted(linked.items())}


def evidence(code, groups, browser, archive, counters):
    values = []
    for key in BROWSER + ARCHIVE if code.startswith("W") else BROWSER:
        hits = matched(code, groups, key, browser if key in BROWSER else archive)
        values.append([f"{n}:{letters}" for n, letters in hits.items()])
        for pair in PAIRS:
            counters[key][pair] += int(any(set(pair) <= set(letters) for letters in hits.values()))
    return values


def w_scope(group, row, ui, python, skipped=False):
    """Rank evidence for display while retaining the overlapping evidence in independent columns."""
    require(group in GROUPS and len(group) == 1, "Unknown group")
    require(group in "AB" or not (ui or python or skipped), "No Python or mock fallback for Rust")
    facts = classify_w(row, ui, python)
    indirect = bool(field(row["归档间接"])) or any(
        field(r["有效组"]) or field(r["仅接口组"]) for r in ui.values()
    )
    failed = (
        skipped
        or any(field(row[k]) for k in (BROWSER[1], *ARCHIVE[-2:]))
        or any(field(r["失败或跳过组"]) for r in ui.values())
    )
    levels = (
        ("联调观察", facts["联调观察"]),
        ("归档检查", facts["归档检查"]),
        ("条件或负例", facts["归入条件或负例"]),
        ("模拟直接", facts["归入模拟直接"]),
        ("Python参考", facts["归入Python参考"]),
        ("间接或触发", indirect),
        ("仅失败或跳过", failed),
        ("无证据", True),
    )
    level = next(k for k, present in levels if present)
    state = "部分验证" if facts["联调或归档检查"] or facts["归入条件或负例"] else "未测试"
    require(row["浏览器依据"] == state, "Different group evidence level")
    return state, level, facts


def f_scope(group, row, related, python):
    require(group in tuple(GROUPS) and (group in "AB" or not python), "No Python fallback for Rust")
    facts = classify_f(row, related, python)
    n = sum(w["联调或归档检查"] or w["归入条件或负例"] for w in related)
    simulated = sum(w["模拟任一内核"] or w["Node"] for w in related)
    require(
        len(related) == int(row["生效交互"]) and n == int(row["有观察交互"]),
        "Different F/W runtime totals",
    )
    # The W references remain a separate count even when all were exercised.
    return ("部分验证" if facts["联调观察"] else "未测试"), str(n), str(simulated), facts


def ui_refs(items):
    return [items[s]["观察"] + "@" + items[s]["行"] for s in SCOPES]


def rows_for(items, runtime, ui, units, browser, archive):
    interactions, features, old = [], [], []
    counts = {prefix: {g: defaultdict(Counter) for g in GROUPS} for prefix in "FW"}
    common = {prefix: defaultdict(Counter) for prefix in "FW"}
    ws = {g: {} for g in GROUPS}
    w_line = {}
    for code, info in items.items():
        item = info["item"]
        if not code.startswith("W") or field(item["替换终点"]):
            continue
        w_line[code] = len(interactions) + 2
        row = [code, item["名称"], str(info["line"]), str(info["index"]), item["归属F"]]
        tests = units.get(code, {})
        for g in GROUPS:
            state, level, facts = w_scope(
                g,
                runtime[g][code],
                ui[g][code] if g in "AB" else {},
                g in "AB" and bool(tests.get("通过")),
                g in "AB" and bool(tests.get("跳过")),
            )
            ws[g][code] = facts
            row.extend([state, level])
            counts["W"][g]["状态"][state] += 1
            counts["W"][g]["依据"][level] += 1
            counts["W"][g]["分项"].update(facts)
        row.extend(evidence(code, runtime, browser, archive, common["W"]))
        row.extend(ui_refs(ui[g][code]) for g in "AB")
        row.extend(refs(tests.get(k, ())) for k in PYTHON)
        interactions.append(row)
    for code, info in items.items():
        item = info["item"]
        row = [code, item["名称"], str(info["line"]), str(info["index"])]
        if code.startswith("W"):
            successors = field(item["替换终点"])
            if successors:
                require(
                    all(runtime[g][code]["后继"] == item["替换终点"] for g in GROUPS),
                    "Different successor",
                )
                old.append(row + [successors, [str(w_line[k]) for k in successors]])
            continue
        related = field(item["生效W"])
        row.extend([item["验收入口"], str(len(related))])
        tests = units.get(code, {})
        simulated = []
        for g in GROUPS:
            state, n, mock, facts = f_scope(
                g, runtime[g][code], [ws[g][w] for w in related], g in "AB" and bool(tests.get("通过"))
            )
            row.extend([state, n])
            if g in "AB":
                simulated.append(mock)
            counts["F"][g]["状态"][state] += 1
            counts["F"][g]["分项"].update(facts)
        row.extend(evidence(code, runtime, browser, archive, common["F"]))
        row.extend(simulated)
        row.extend(refs(tests.get(k, ())) for k in PYTHON)
        features.append(row)
    return features, interactions, old, counts, common


def show(code, items, runtime, ui, browser, archive, profiles, inputs, tables):
    require(code in items, "Unknown F or W")
    info = items[code]
    name = "features" if code.startswith("F") else "interactions"
    if code.startswith("W") and field(info["item"]["替换终点"]):
        name = "successors"
    header, rows = tables[name]
    line, row = next((i, r) for i, r in enumerate(rows, 2) if r[0] == code)
    result = {
        "编号": code,
        "主线定义": f"{info['path']}:{info['line']}",
        "汇总行": f"{name}.tsv:{line}",
        "汇总": dict(zip(header.split(), map(cell, row), strict=True)),
    }
    if name != "successors":
        if code.startswith("W"):
            result["模拟"] = {g: ui[g][code] for g in "AB"}
        else:
            result["生效W"] = field(info["item"]["生效W"])
        fields = BROWSER + ARCHIVE if name == "interactions" else BROWSER
        result["各组原始行号"] = {g: {k: runtime[g][code][k] for k in fields} for g in GROUPS}
        for title, names, pointers, data in (
            ("联调输入", BROWSER, browser, profiles),
            ("归档输入", ARCHIVE if code.startswith("W") else (), archive, inputs),
        ):
            indexes = sorted({i for k in names for i in matched(code, runtime, k, pointers)})
            result[title] = {
                str(i): data[i - 2]
                if title == "联调输入"
                else dict(zip(ARCHIVE_FIELDS.split(), map(cell, data[i - 2]), strict=True))
                for i in indexes
            }
    return result


def run(number, out=None, lookup=None):
    metadata, items, runtime, ui, units, browser, archive, profiles, inputs = read_inputs(number)
    features, interactions, old, counts, common = rows_for(items, runtime, ui, units, browser, archive)
    require(
        (len(features), len(interactions), len(old)) == (1442, 7152, 6)
        and all(counts["F"][g]["分项"]["无生效交互"] == 500 for g in GROUPS),
        "Incomplete F/W scope",
    )
    tables = dict(
        features=(F_FIELDS, features),
        interactions=(W_FIELDS, interactions),
        successors=(OLD_FIELDS, old),
        **{"archive-inputs": (ARCHIVE_FIELDS, inputs)},
    )
    if lookup:
        report = show(lookup, items, runtime, ui, browser, archive, profiles, inputs, tables)
        print(
            json.dumps(dict(number=number, batch=metadata["batch"], **report), ensure_ascii=False, indent=2)
        )
        return
    out.mkdir()
    for name, (cols, rows) in tables.items():
        table(out / (name + ".tsv"), cols, rows)
    summary = dict(
        **metadata,
        counts=counts,
        shared=common,
        successors=len(old),
        archiveSelections=Counter(r[3] for r in inputs),
        sha256={k + ".tsv": digest(out / (k + ".tsv")) for k in tables},
    )
    with (out / "summary.json").open("x") as f:
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2), file=f)
    for g in GROUPS:
        print(number, g, dict(counts["F"][g]["状态"]), dict(counts["W"][g]["依据"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("number", choices=tuple(BATCHES))
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--lookup")
    args = cli.parse_args()
    run(args.number, args.out, args.lookup)
