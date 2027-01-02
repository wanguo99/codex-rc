"""Join unchanged 017 provenance to the separate, reviewed 017-rules inventory."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from baseline_scope import read_rows
from batch import ROOT, FE, BE, git, require
from browser_matrix import ORDER
import coverage_index as book
from observations import field
import recheck_coverage_inputs as evidence
from scripts.build.common import digest

RULES = "8e1e7347c34440738a87baf6ce4a6781f71cebd7"
OUTPUT = evidence.COMPARISON.parent / "recheck"
WINDOWS_HOST = {"F01-049", "F01-050", "F01-051", "F05-033", "F24-113", "F24-114", "F24-115", "F24-116"}
CORE = {
    "F02",
    "F03",
    "F04",
    "F05",
    "F06",
    "F07",
    "F08",
    "F10",
    "F11",
    "F12",
    "F13",
    "F14",
    "F15",
    "F20",
    "F23",
}


def records(path, sha=RULES):
    return book.index(book.jsonlines(sha, f"{book.BOOK}/{path}.jsonl"), path)


def changed(old, new):
    book.exact(old, new, "Review added or retired IDs separately")
    return {k for k in old if old[k] != new[k]}


def product(pins, kind, table):
    section, branch, track, status = {
        "F": ("features", BE, "backend", "Rust记录"),
        "W": ("interactions", FE, "frontend", "前端记录"),
    }[kind]

    def rows(sha):
        return book.index(book.domains(sha, section, kind), section)

    live = rows(RULES)
    delta = changed(rows(pins["main"]), live)
    conditions = "acceptance/" + section[:-1]
    tests = records(conditions)
    require(delta == changed(records(conditions, pins["main"]), tests), f"{kind} acceptance drift")
    book.exact(live, tests, conditions)
    progress = book.index(book.jsonlines(pins[branch], f"docs/progress/{track}.jsonl"), track)
    book.exact(live, progress, track)
    require([r[kind] for r in table] == sorted(live), "Missing or reordered ledger")
    for row in table:
        code = row[kind]
        latest = book.latest(progress[code])
        require(
            row[status] == latest["status"] and row["来源提交"] == book.cell(latest.get("commit")),
            f"Incorrect upstream status {code}",
        )
    return live, delta


def audit_inventory(pins, matrix, features, interactions):
    f, df = product(pins, "F", features)
    w, dw = product(pins, "W", interactions)
    web = records("contracts/web")
    ops = records("mappings/operations")
    links = records("mappings/interaction-feature")
    book.exact(w, links, "W→F")
    book.exact(web, ops, "Operation mapping")
    api = json.loads(git(ROOT, "show", f"{RULES}:docs/api-v2.json"))
    count, frames = book.protocols(
        api, web, ops, book.jsonlines(RULES, f"{book.BOOK}/contracts/websocket.jsonl"), f
    )
    events = json.loads(git(ROOT, "show", f"{RULES}:docs/events-v2.json"))
    endpoints = {"events": events["x-path"], "terminal": events["x-ssh-terminal"]["path"]}
    require(
        all(web[k]["transport"] == ["WEBSOCKET " + endpoints[channel]] for k, channel, *_ in frames),
        "Changed channel endpoint",
    )
    evidence.compare_table(evidence.COMPARISON / "websocket.tsv", frames)
    service = evidence.service(pins, matrix, {k for k in ops if k.startswith("H")})
    active = {key for key, value in w.items() if "life" not in value}
    by_feature = defaultdict(list)
    by_operation = defaultdict(list)
    totals = defaultdict(Counter)
    for row in interactions:
        key = row["W"]
        owners = links[key]["features"]
        require(
            owners
            and owners == field(row["归属F"])
            and len(set(owners)) == len(owners)
            and set(owners) <= f.keys(),
            f"Unknown or repeated owner {key}",
        )
        ends = sorted(book.terminals(key, w)) if key not in active else []
        require(field(row["替换终点"]) == ends, f"Lifecycle drift {key}")
        if ends:
            continue
        for owner in owners:
            by_feature[owner].append(key)
        for op in w[key]["transport"]:
            by_operation[op].append(key)
        for name, title in zip(book.RELATIONS, ("直接操作", "前置", "示例"), strict=True):
            codes = w[key].get(name, [])
            require(set(codes) <= ops.keys() and codes == field(row[title]), f"Stale operation {key}/{title}")
            totals[name].update(codes)
    for row in features:
        require(by_feature.get(row["F"], []) == field(row["生效W"]), f"Invalid inverse links {row['F']}")
    book.exact(f.keys() - by_feature.keys(), records("mappings/independent"), "Independent F")
    for key, op in ops.items():
        expected = [totals[k][key] for k in book.RELATIONS]
        require(
            expected == [op[k] for k in ("calls", "requires", "examples")], f"Relation count mismatch {key}"
        )
    oa = records("acceptance/operations")
    book.exact(ops, oa, "Operation tests")
    evidence.compare_table(
        evidence.COMPARISON / "operations.tsv",
        [
            [
                k,
                web[k]["transport"],
                v["owners"],
                v["alsoDeclaredBy"],
                by_operation[k],
                v["messages"],
                book.refs(oa[k]),
            ]
            for k, v in sorted(ops.items())
        ],
    )
    edits = changed(records("contracts/web", pins["main"]), web)
    info = dict(
        features=len(f),
        active=len(active),
        replaced=len(w) - len(active),
        independent=len(f) - len(by_feature),
        links=sum(map(len, by_feature.values())),
        operations=len(ops),
        http=count,
        wsRows=len(frames),
        changedF=sorted(df),
        changedW=sorted(dw),
        changedOperations=sorted(edits),
        service=service,
    )
    return active, df, dw, info


def level(owners, priority, urgent):
    if set(owners) <= WINDOWS_HOST:
        return "S3"
    if urgent or "F14-028" in owners or any(priority[k] in ("P0", "P1") for k in owners):
        return "R1"
    return "R2" if any(k[:3] in CORE for k in owners) else "R3"


def mark(row):
    # Position in observations.business_tables. Never promote an interrupt, indirect link or affected ID.
    tags = "".join(
        letter
        for letter, i in (("S", 3), ("R", 5), ("C", 6), ("I", 7), ("X", 4), ("F", 8), ("L", 9))
        if row[i]
    )
    require(row[2] in ("部分验证", "未测试"), "Unknown active status")
    require((row[2] == "部分验证") == any(tag in tags for tag in "SRC"), f"Conflicting evidence for {row[0]}")
    return tags


def build(output):
    pins, matrix = evidence.frozen()
    features, interactions = (
        read_rows(evidence.COMPARISON / f"{name}.tsv") for name in ("features", "interactions")
    )
    active, df, dw, inventory = audit_inventory(pins, matrix, features, interactions)
    history = evidence.history()
    indexes = evidence.reconstruct(pins, matrix, features, interactions)
    ui = {g: evidence.simulation(matrix, active, g) for g in "AB"}
    gaps = evidence.gaps(pins, matrix)
    priority = {r["F"]: r["优先级"] for r in features}
    statistics = {g: Counter() for g in ORDER}
    rows = []
    shared = Counter()
    for line, r in enumerate(interactions, 2):
        key = r["W"]
        if key not in active:
            continue
        owners = field(r["归属F"])
        urgent = key in dw or r["前端记录"] in ("测试异常", "存在功能差距")
        risk = level(owners, priority, urgent)
        marks = []
        for g in ORDER:
            tags = mark(indexes[g][key])
            marks.append(tags)
            primary = next((t for t in "SRC" if t in tags), "absent")
            stats = statistics[g]
            stats[primary] += 1
            if primary == "absent":
                stats["absent" + risk] += 1
            else:
                stats["partial"] += 1
                stats["changedObserved"] += int(key in dw)
                stats["overlap"] += int(sum(t in tags for t in "SRC") > 1)
                stats["alsoLatestFailed"] += int("L" in tags)
        mask = "".join(g for g, tags in zip(ORDER, marks, strict=True) if any(t in tags for t in "SRC"))
        shared[mask or "none"] += 1
        rows.append(
            [key, str(line), owners, risk, "改" if key in dw else "", *marks, ui["A"][key], ui["B"][key]]
        )
    book.table(output / "interactions.tsv", "W 017行 归属F 补验 定义 A B C D 模拟A 模拟B", rows)
    func = []
    for line, r in enumerate(features, 2):
        key = r["F"]
        risk = level([key], priority, key in df or r["Rust记录"] == "部分实现")
        observations = []
        for g in ORDER:
            row = indexes[g][key]
            observations.append(row[2] + ("S" if row[3] else ""))
            statistics[g]["Fdirect"] += int(bool(row[3]))
            statistics[g]["FwithW"] += int(row[2] != "0")
        func.append(
            [
                key,
                str(line),
                r["验收入口"],
                risk,
                "改" if key in df else "",
                str(len(field(r["生效W"]))),
                *observations,
            ]
        )
    book.table(output / "features.tsv", "F 017行 入口 补验 定义 生效W A B C D", func)
    for g, s in statistics.items():
        require(
            s["partial"] == history["017"][g] and s["partial"] + s["absent"] == len(active),
            f"Incorrect total {g}",
        )
    result = dict(
        rules=RULES,
        evidence=evidence.EVIDENCE,
        batch=matrix["batch"],
        pins=pins,
        inventory=inventory,
        history=history,
        observations=statistics,
        observedGroups=shared,
        observedGaps=gaps,
        tables={p.name: digest(p) for p in output.glob("*.tsv")},
    )
    with (output / "coverage.json").open("x") as f:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2), file=f)
    return statistics


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--export", type=Path, help="Write to a new directory instead of checking committed tables"
    )
    args = cli.parse_args()
    if args.export:
        args.export.mkdir()
        print(build(args.export))
        return
    with TemporaryDirectory() as scratch:
        stats = build(Path(scratch))
        for path in Path(scratch).iterdir():
            require(path.read_bytes() == (OUTPUT / path.name).read_bytes(), f"Stale report {path.name}")
    print({g: s["partial"] for g, s in stats.items()})


if __name__ == "__main__":
    main()
