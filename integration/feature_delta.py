"""Compute a frontend-only recheck scope. No application, test or browser is started."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from batch import FE, read_pins
from coverage_index import BOOK, RELATIONS, domains, exact, index, jsonlines, protocols, table, terminals
import feature_delta_sources as sources
from feature_delta_entries import policy
from scripts.build.common import digest, require

EXACT = "精确关联"
NEAR = "保守复验"
RECHECK = "定位待核"
TERMINAL_FILES = (
    sources.UI + "features/terminal/",
    sources.UI + "adapters/terminal/",
    sources.UI + "ports/terminal.ts",
    sources.UI + "application/queries/useTerminalReports.ts",
    sources.TESTS + "fe13/access-terminal.test.mjs",
)
BUILD = {
    "F24-058": "核对包内版本和页面来源",
    "F24-059": "导出的资源包含按需模块",
    "F24-097": "两组单文件使用本批新页面",
    "F24-098": "首屏、分块、压缩件和预算",
    "F24-099": "旧页面仍可读取原有不可变资源",
    "F24-103": "构建检查与套件未跳过",
    "F24-104": "生成契约与浏览器适配器边界",
    "F24-107": "浏览器协同及回执",
    "F24-138": "终端摘要与检查模块按职责加载",
    "F24-155": "打包器、压缩器及锁文件",
    "F24-161": "旧首页及资源切换",
}
BINDINGS = (
    "assertions",
    "conditions",
    "driver",
    "unit",
    "skipped",
    "relatedPython",
    "handlers",
    "rust",
    "relatedRuns",
    "supplement",
    "scripts",
    "suites",
    "unconfirmed",
    "follow",
)


class Book:
    def __init__(self, pins):
        base = self.base = pins["main"]

        def load(name):
            return index(jsonlines(base, f"{BOOK}/{name}.jsonl"), name)

        self.features = index(domains(base, "features", "F"), "F")
        self.ui = index(domains(base, "interactions", "W"), "W")
        self.links = load("mappings/interaction-feature")
        self.web = load("contracts/web")
        self.ops = load("mappings/operations")
        self.ledger = index(jsonlines(pins[FE], sources.LEDGER), "frontend")
        self.accept = {}
        for title, data in (("feature", self.features), ("interaction", self.ui), ("operations", self.ops)):
            tests = load("acceptance/" + title)
            exact(data, tests, title)
            self.accept.update(tests)
        exact(self.ui, self.ledger, "frontend")
        exact(self.ui, self.links, "ownership")
        exact(self.web, self.ops, "protocols")
        self.active = {k for k, row in self.ui.items() if "life" not in row}
        for key, row in self.ui.items():
            owners = self.owners(key)
            require(owners and owners <= self.features.keys(), f"Unknown feature for {key}")
            exact(owners, self.ledger[key]["features"], key)
            require((key in self.active) == (self.ledger[key]["life"] == "生效"), "Wrong W lifecycle")
            require(terminals(key, self.ui) <= self.active, "Unresolved replacement")
            for field in RELATIONS:
                require(set(row.get(field, [])) <= self.ops.keys(), "Unknown protocol")
        api = json.loads(sources.content(base, "docs/api-v2.json"))
        ws = jsonlines(base, BOOK + "/contracts/websocket.jsonl")
        http, self.frames = protocols(api, self.web, self.ops, ws, self.features)
        require(
            (len(self.features), len(self.ui), len(self.active), http, len(self.frames))
            == (1442, 7158, 7152, 114, 66),
            "Review changed inventory",
        )
        self.ids = self.features.keys() | self.ui.keys()

    def owners(self, key):
        return set(self.links[key]["features"])


def selected(book, delta, anchors, titles, ledger, assets=()):
    """A literal match is kept distinct from a same-file, domain or build-policy association."""
    why = defaultdict(set)
    exact_ids, unresolved = set(), set()
    for k, kind, *_ in anchors + titles:
        require(k in book.ids, "Missing change key")
        why[k].add(kind)
        if kind in ("变更行", "标题变更"):
            exact_ids.add(k)
        if kind == RECHECK:
            unresolved.add(k)
    for k, kind, *_ in ledger:
        require(k in book.ids, "Missing ledger key")
        why[k].add(kind)
    if assets:
        direct_features = set()
        for name, w, owners, *_ in assets:
            require(w in book.active and book.owners(w) == set(owners), "Unresolved lazy entry")
            why[w].add("入口定位 " + name)
            exact_ids.add(w)
            direct_features.update(owners)
        for w in book.active:
            if w not in exact_ids and book.owners(w) & direct_features:
                why[w].add("同功能入口和恢复")
        for feature in ("F01-031", "F01-032", "F01-033"):
            require(feature in book.features, "Review cached entry points")
            why[feature].add("首页与静态入口刷新")
    if any(path.startswith(TERMINAL_FILES) for path in delta):
        for k in book.features:
            if k.startswith("F20-"):
                why[k].add("终端域")
        for k in book.active:
            if k.startswith("W23-") or any(f.startswith("F20-") for f in book.owners(k)):
                why[k].add("终端域")
    if sources.VITE in delta or sources.TESTS + "build-dependencies.mjs" in delta:
        for k, condition in BUILD.items():
            require(k in book.features, "Review build boundary")
            why[k].add(condition)
    # Never expand a changed feature to every owner's W automatically.
    for k in sorted(set(why) & book.ui.keys()):
        if k not in book.active:
            for terminal in terminals(k, book.ui):
                why[terminal].add("历史替换 " + k)
            del why[k]
    for k in sorted(why.keys() & book.active):
        for f in book.owners(k):
            if k in exact_ids:
                exact_ids.add(f)
                why[f].add("精确W归属")
            else:
                why[f].add("保守W归属")
    rank = {k: EXACT if k in exact_ids else RECHECK if k in unresolved else NEAR for k in why}
    return rank, why


def operation_rows(book, rank):
    owners = defaultdict(list)
    linked = defaultdict(lambda: defaultdict(list))
    for key in sorted(book.active & rank.keys()):
        for relation in RELATIONS:
            for op in book.ui[key].get(relation, []):
                linked[op][rank[key], relation].append(key)
    for op, item in sorted(book.ops.items()):
        for feature in item["owners"]:
            owners[feature].append(op)
        for kind in ("owners", "alsoDeclaredBy"):
            for f in sorted(set(item[kind]) & rank.keys()):
                linked[op][rank[f], kind].append(f)
    rows, labels = [], {}
    for op, groups in sorted(linked.items()):
        if groups.get((EXACT, "transport")):
            kind = "精确W直连"
        elif groups.get((EXACT, "requires")):
            kind = "精确W前置"
        elif groups.get((EXACT, "examples")):
            kind = "精确W示例"
        elif any(k == EXACT for k, _ in groups):
            kind = "精确F声明"
        else:
            kind = "保守关联"
        labels[op] = kind
        other = [
            relation + "." + key
            for (level, relation), keys in sorted(groups.items())
            if level != EXACT
            for key in keys
        ]
        rows.append(
            [
                op,
                book.web[op]["transport"],
                kind,
                *(groups.get((EXACT, r), []) for r in RELATIONS),
                groups.get((EXACT, "owners"), []),
                groups.get((EXACT, "alsoDeclaredBy"), []),
                other,
                book.ops[op]["messages"],
            ]
        )
    frames = []
    for n, (op, channel, name, direction, features, _) in enumerate(book.frames, 1):
        if op in labels:
            direct = sorted(f for f in features if rank.get(f) == EXACT)
            neighbor = sorted(f for f in features if f in rank and f not in direct)
            frames.append([str(n), op, channel, name, direction, labels[op], direct, neighbor])
    return owners, labels, rows, frames


def scope_rows(book, rank, why, owners):
    features, interactions, linked = [], [], defaultdict(list)
    for key in sorted(rank.keys() & book.active):
        item = book.ui[key]
        for f in book.owners(key):
            linked[f].append(key)
        interactions.append(
            [
                key,
                rank[key],
                item["name"],
                item["screen"],
                sorted(book.owners(key)),
                sorted(why[key]),
                *(item.get(field, []) for field in RELATIONS),
            ]
        )
    for key in sorted(rank.keys() & book.features.keys()):
        item = book.features[key]
        scope = (
            "前端与服务"
            if item["frontend"] and item["backend"]
            else "前端"
            if item["frontend"]
            else "服务或运维"
        )
        features.append(
            [
                key,
                rank[key],
                item["name"],
                scope,
                sorted(why[key]),
                owners[key],
                [w for w in linked[key] if rank[w] == EXACT],
                [w for w in linked[key] if rank[w] != EXACT],
            ]
        )
    return features, interactions


def test_sources(book):
    sources_by_id = {}

    def records(name):
        return jsonlines(book.base, BOOK + "/evidence/runtime/" + name + ".jsonl")

    for category in ("anchors", "python", "web", "rust", "runs", "supplement"):
        for i, r in enumerate(records(category), 1):
            key = r.get("id")
            if not key or (category == "web" and r["record"] != "python"):
                continue
            require(key not in sources_by_id, "Duplicate test ID")
            location = r.get("actual") or r.get("source") or f"evidence/runtime/{category}.jsonl:{i}"
            name = r.get("test") or r.get("case") or r.get("kind") or r.get("area", "")
            sources_by_id[key] = location, name
    return sources_by_id


def test_rows(book, rank, operations):
    tests = test_sources(book)
    records = defaultdict(lambda: defaultdict(list))
    delta = list(jsonlines(book.base, BOOK + "/changes/verification.jsonl"))
    for identifier, level in sorted((rank | operations).items()):
        item = book.accept[identifier]
        for historical, row in ((False, item), (True, item.get("previous", {}))):
            if "delta" in row:
                change = row["delta"]
                commit = change["commit"] if isinstance(change, dict) else row["revision"]
                matches = [
                    str(i)
                    for i, update in enumerate(delta, 1)
                    if update["commit"] == commit
                    and (identifier in update["items"] or identifier in operations)
                ]
                require(matches, "Missing historical verification")
                pointer = "changes/verification.jsonl:" + ",".join(matches)
                label = "协议同提交增量记录" if identifier in operations else "历史增量记录"
                records["delta", commit, pointer, label][level].append(identifier)
            for field in BINDINGS:
                for key in row.get(field, []):
                    if field in ("scripts", "unconfirmed", "suites", "follow"):
                        where, title = "", ""
                    else:
                        require(key in tests, f"Missing test location for {key}")
                        where, title = tests[key]
                    marker = ("previous." if historical else "") + field
                    records[marker, key, where, title][level].append(identifier)
    return [
        [
            *identity,
            sorted(set(usage.get(EXACT, []))),
            sorted(set(usage.get("精确W直连", []))),
            sorted(
                {
                    item
                    for level, items in usage.items()
                    if level not in (EXACT, "精确W直连")
                    for item in items
                }
            ),
        ]
        for identity, usage in sorted(records.items())
    ]


def result_counts(data):
    return dict(sorted(Counter(r[1] for r in data).items()))


def emit(out, files, summary):
    out.mkdir()
    results = {}
    for key, (header, rows) in files.items():
        path = out / (key + ".tsv")
        table(path, header, rows)
        results[path.name] = dict(rows=len(rows), sha256=digest(path))
    summary["tables"] = results
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    )
    return summary


def report(before, after, out):
    fixed = sources.source_check(before, after)
    old, new = before[FE], after[FE]
    delta = sources.changes(old, new)
    book = Book(after)
    anchors = sources.anchor_rows(old, new, delta, book.ids)
    titles = sources.test_rows(old, new, delta, book.ids)
    ledger = sources.ledger_rows(new, delta, book.ledger)
    assets, manual = policy(old, new, delta, book)
    rank, why = selected(book, delta, anchors, titles, ledger, assets)
    owners, levels, operations, frames = operation_rows(book, rank)
    features, interactions = scope_rows(book, rank, why, owners)
    tests = test_rows(book, rank, levels)
    entries = sources.commands(new, sources.test_importers(new, delta))
    files = {
        "files": ("路径 类型 旧对象 新对象 删除行 新增行 旧范围 新范围", [c.row() for c in delta.values()]),
        "anchors": ("编号 关系 FE13原始定位 旧版定位 本版定位 定位规则变化", anchors),
        "titles": ("编号 关系 来源 定位 标题编号段", titles),
        "ledger": ("编号 关系 历史定位 原提交 本版路径 旧记录", ledger),
        "features": ("F 范围 名称 入口 依据 主责操作 精确W 保守W", features),
        "interactions": ("W 范围 名称 界面 归属F 依据 直连 前置 示例", interactions),
        "operations": (
            "操作 传输 范围 精确W直连 精确W前置 精确W示例 精确主责F 精确其他F 保守关联 消息",
            operations,
        ),
        "websocket": ("序号 操作 通道 消息 方向 操作范围 精确F 保守F", frames),
        "tests": ("关系 编号或入口 历史定位 历史名称或类别 精确FW 精确W直连操作 其他关联", tests),
        "entries": ("测试文件 关系 变更入口 npm脚本 导入链", entries),
    }
    summary = {
        "before": before,
        "after": after,
        "sameObjects": fixed,
        "productBase": sources.PRODUCT,
        "affectedBuilds": ["B", "D"]
        if any(p.startswith(sources.UI) or p == sources.VITE for p in delta)
        else [],
        "runtime": False,
        "counts": {
            "changes": dict(Counter(sources.scope(p) for p in delta)),
            "anchors": result_counts(anchors),
            "anchorIds": dict(Counter(k[0] for k in {r[0] for r in anchors})),
            "titles": result_counts(titles),
            "titleIds": len({r[0] for r in titles if r[1] == "标题变更"}),
            "ledger": result_counts(ledger),
            "features": result_counts(features),
            "interactions": result_counts(interactions),
            "operations": dict(Counter(levels.values())),
            "frames": len(frames),
            "tests": dict(Counter(r[0] for r in tests)),
            "entries": result_counts(entries),
        },
    }
    if assets:
        files["lazy"] = ("模块 W 归属F 构建配置 实际引入 提示来源 变更测试 复验条件", assets)
        summary["manualRetry"] = manual
    return emit(out, files, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for item in ("before", "after", "out"):
        parser.add_argument(item, type=Path)
    args = parser.parse_args()
    findings = report(read_pins(args.before), read_pins(args.after), args.out)
    print(json.dumps(findings["counts"], sort_keys=True, ensure_ascii=False))
