"""Bidirectional review of source locations. Attribution is separate from test outcomes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import json

from bindings import interactive, read_bindings
from catalog import DOMAINS, WS, index, load, locations, mapping, paths, source
from common import BASE, DOC, WORK, read, require
from routes import audit, EXTRA
from scan import REPOSITORY

SYMBOLS = {"fn", "test", "type"}
CONTROL = {
    "config",
    "config-key",
    "cli",
    "dispatch",
    "option",
    "hook",
    "worker",
    "route",
    "rpc",
    "sql",
    "migration",
    "event-name",
}
PUBLIC = {
    "GET /": "F01-031",
    "GET /login": "F01-031",
    "GET /central/": "F01-032",
    "GET /central/login": "F01-032",
    "GET /central/sw.js": "F01-032",
    "GET /manifest.webmanifest": "F01-033",
    "GET /icons/{name}": "F01-033",
    "GET /sw.js": "F01-033",
}
SPECIAL = {
    "历史保留",
    "生成代码",
    "生成契约",
    "测试工具",
    "测试",
    "测试入口",
    "测试夹具",
    "占位登记",
    "类型",
    "契约",
    "Rust 对照",
}
EVIDENCE_LABEL = {
    "区段": "人工按源码区段核对",
    "位置": "功能清单中的直接引用",
    "路由": "按方法与路径关联",
    "协议": "按协议名或通道控制行为关联",
    "符号": "同一函数、类型或测试定义内的引用",
    "调用": "同文件命名调用或路由函数，可静态对应",
    "结构": "按相同数据库对象的定义关联",
    "专用": "所在区段有独立归类理由",
    "辅助": "文件内共用实现或支撑材料，不单列为行为",
    "测试辅助": "共用测试场景或断言，按具体用途登记，未计为单项通过",
}


def table(name, width):
    for no, line in enumerate(read(DOC / name).splitlines(), 1):
        data = line.split("|")
        require(len(data) == width and all(x.strip() == x and x for x in data), f"{name}:{no} 列或空白错误")
        yield data


def group(names, valid):
    items = names.split(",")
    require(len(set(items)) == len(items) and set(items) <= valid, f"标识符异常 {names}")
    return set(items)


def scope():
    db = {}
    for p, kind, domains, reason in table("scope.psv", 4):
        require(p not in db and p in paths(), f"重复或未知路径 {p}")
        group(domains, DOMAINS.keys())
        require(len(reason) > 5, f"缺少归类理由 {p}")
        db[p] = (kind, domains, reason)
    require(db.keys() == paths().keys(), f"文件漏项 {paths().keys() - db.keys()}")
    return db


def exclusions():
    result = defaultdict(dict)
    for p, span, kind, note in table("exclusions.psv", 4):
        a, b = map(int, span.split("-"))
        require(p in paths() and 1 <= a <= b <= len(source(p)), f"{p} {span}")
        for i in range(a, b + 1):
            require(i not in result[p], f"重复排除 {p}:{i}")
            result[p][i] = (kind, note)
    return result


def channels(ids, anchors):
    declared = json.loads(read(WORK / BASE["main"] / "docs/events-v2.json"))
    term = declared["x-ssh-terminal"]
    spec = {
        "events": {
            schema["properties"]["type"]["const"]
            for schema in declared["$defs"].values()
            if "const" in schema.get("properties", {}).get("type", {})
        },
        "terminal": set(term["control"]) | set(term["server"]),
    }
    require({declared["x-path"], term["path"]} == {k[3:] for k in WS}, "WS path changed")
    records = {}
    for channel, direction, kind, codes, note, refs in table("channels.psv", 6):
        require(channel in spec and direction in {"客户端", "服务端", "双向"}, f"{channel} {direction}")
        require((channel, kind) not in records, f"重复通道行为 {channel} {kind}")
        records[(channel, kind)] = (direction, group(codes, ids), note, refs)
        for p, i in locations(12, refs):
            anchors[p][i].update(codes.split(","))
    for channel, names in spec.items():
        expected = names | {"握手", "1008"}
        missing = expected - {kind for chan, kind in records if chan == channel}
        require(not missing, f"{channel} 未核销 {missing}")
    for k in ("control", "server"):
        for kind in term[k]:
            require(records["terminal", kind][0] == ("客户端" if k == "control" else "服务端"), kind)
    require({"二进制输入", "二进制输出"} <= {k for c, k in records if c == "terminal"}, "缺终端二进制")
    return records, spec


def protocol(ids, units):
    records = {}
    for name, kind, codes, note in table("protocol.psv", 4):
        require(name not in records, f"重复协议 {name}")
        records[name] = (kind, group(codes, ids), note)
    names = {n for chunk in units.values() for _, k, _, _, _, n, _ in chunk if k == "rpc"}
    require(names == records.keys(), f"原生协议变更 {names ^ records.keys()}")
    return records


def union(sets):
    result = set()
    for s in sets:
        result.update(s)
    return result


@dataclass(slots=True)
class Line:
    kind: str
    start: int
    end: int
    owner: str
    name: str
    detail: str
    ids: set
    basis: str
    note: str = ""
    category: str = ""


class Ledger:
    def __init__(self, rows):
        self.rows = rows
        self.ids = {row[0] for row in rows}
        self.files = scope()
        self.helpers = {}
        for p, note in table("helpers.psv", 2):
            require(p in self.files and p not in self.helpers and "tests/" in p, p)
            self.helpers[p] = note
        self.ignored = exclusions()
        self.anchors, self.by_route = mapping(rows)
        self.ranges = read_bindings(self.ids)
        self.channels, self.messages = channels(self.ids, self.anchors)
        self.main, self.rust, self.stubs = audit()
        for key, ref in PUBLIC.items():
            require(ref in self.by_route[key], f"缺少公开入口 {key} {ref}")
        require(
            self.main.keys() == self.by_route.keys(),
            f"路由范围变化 {self.main.keys() ^ self.by_route.keys()}",
        )
        self.handlers = defaultdict(set)
        for key, unit in self.main.items():
            p, _, i, _, name, _, _ = unit
            self.handlers[p, name].update(self.by_route[key])
        for key, (p, i, name, kind) in self.rust.items():
            if key == EXTRA:
                continue
            self.anchors[p][i].update(self.by_route[key])
            if kind in {"注册", "显式部分"}:
                self.handlers[p, name].update(self.by_route[key])
        units = defaultdict(list)
        for side in ["main", "rust"]:
            for u in index(side):
                require(paths()[u[0]] == side, f"错误源码树 {u[0]}")
                units[u[0]].append(u)
        self.protocol = protocol(self.ids, units)
        self.sql = defaultdict(set)
        self.by_file = {}
        self.unclassified = []
        self.symbols = defaultdict(list)
        for p in sorted(paths()):
            self.by_file[p] = self.classify(p, units[p])
        self.migrations = {int(x.name): x for x in self.by_file[REPOSITORY] if x.kind == "migration"}
        require(sorted(self.migrations) == list(range(1, 26)), "复核数据库版本")
        require(
            sum(map(len, units.values())) == json.loads(read(WORK / "unassigned.json"))["initialUnits"],
            "代码单元数量不一致",
        )

    def direct(self, p, k, i, name):
        if k == "route" and p.startswith("backend/"):
            return set(self.by_route[name]), "路由"
        if k == "rpc":
            if p.startswith("scripts/") and (assigned := self.ranges[p].get(i)):
                return assigned | self.anchors[p].get(i, set()), "区段"
            return self.protocol[name][1] | self.ranges[p].get(i, set()), "协议"
        if k == "event-name" and ("events", name) in self.channels:
            return set(self.channels["events", name][1]), "协议"
        if k == "fn" and (p, name) in self.handlers:
            return set(self.handlers[p, name]), "调用"
        refs = self.anchors[p].get(i, set())
        if assigned := self.ranges[p].get(i):
            return assigned | refs, "区段"
        if refs:
            return set(refs), "位置"
        if k == "sql" and p.startswith("rust/") and name in self.sql:
            return self.sql[name].copy(), "结构"
        return set(), ""

    def classify(self, p, units):
        kind, domains, reason = self.files[p]
        product = p.startswith(("frontend/src/", "frontend/public/", "frontend/index.html", "backend/"))
        result = []
        anchors = self.anchors[p]
        ranges = self.ranges[p]
        symbols = self.symbols[p]
        for _, k, i, j, o, n, h in units:
            require(1 <= i <= j <= len(source(p)), f"单元行号 {p}:{i}-{j}")
            if i in self.ignored[p]:
                category, note = self.ignored[p][i]
                line = Line(k, i, j, o, n, h, set(), "专用", note, category)
            else:
                ids, how = self.direct(p, k, i, n)
                line = Line(k, i, j, o, n, h, ids, how)
            if k in SYMBOLS:
                if k == "test" and not line.note:
                    # A behavior may cite an assertion inside a test already bound at its declaration.
                    refs = union(v for a, v in anchors.items() if i <= a <= j)
                    if refs - line.ids:
                        line.ids = line.ids | refs
                        if not line.basis:
                            line.basis = "符号"
                if not line.ids and not line.note:
                    refs = union(v for a, v in anchors.items() if i <= a <= j)
                    if not refs and j - i < 350:
                        refs = union(v for a, v in ranges.items() if i <= a <= j)
                    if refs:
                        line.ids, line.basis = refs, "符号"
                symbols.append(line)
            if k == "migration" and not line.note:
                line.ids.update(union(ranges.get(no, ()) for no in range(i, j + 1)))
                line.basis = "结构"
            if k == "sql" and line.ids and p.startswith("backend/"):
                self.sql[n].update(line.ids)
            result.append(line)
        named = defaultdict(list)
        for z in symbols:
            if z.kind == "fn":
                named[z.name].append(z)
        active = []
        for x in result:
            i = x.start
            active = [z for z in active if z.end >= i]
            if not x.ids and not x.note and x.kind not in SYMBOLS:
                if x.kind == "call" and len(named.get(x.name, ())) == 1 and named[x.name][0].ids:
                    x.ids, x.basis = named[x.name][0].ids, "调用"
                elif enclosing := next(
                    (
                        z
                        for z in reversed(active)
                        if z.ids and z.end >= x.end and (z.kind == "test" or z.end - z.start < 350)
                    ),
                    None,
                ):
                    x.ids, x.basis = enclosing.ids, "符号"
            if x.kind in SYMBOLS:
                active.append(x)
            if not x.ids and not x.note:
                if interactive(p, x.kind) or (p.startswith("backend/") and x.kind in CONTROL | SYMBOLS):
                    self.unclassified.append((p, x.kind, i, x.name))
                elif product and x.kind in SYMBOLS and kind not in SPECIAL:
                    self.unclassified.append((p, x.kind, i, x.name))
                x.basis = "辅助"
                if p in self.helpers:
                    x.basis = "测试辅助"
                    x.note = self.helpers[p]
                elif product and kind not in SPECIAL:
                    x.note = (
                        "模块共用的"
                        + {
                            "style": "样式",
                            "media": "布局条件",
                            "binding": "声明",
                            "text": "界面文字",
                            "type": "类型",
                        }.get(x.kind, "表达式或调用")
                        + "。"
                        + reason
                    )
                else:
                    x.note = reason
            require(x.basis and (x.ids or x.note) and x.ids <= self.ids, f"核销失败 {p}:{i}")
        return result

    def symbol(self, p, i, only_test=False):
        return min(
            (s for s in self.symbols[p] if s.start <= i <= s.end and (not only_test or s.kind == "test")),
            key=lambda s: s.end - s.start,
            default=None,
        )

    def verify(self):
        require(not self.unclassified, f"复核入口、协议、函数归属 {self.unclassified[:10]}")
        for name, ids, title, declared, observed, refs in table("findings.psv", 6):
            group(ids, self.ids)
            require(list(locations(12, refs)) and observed != declared, f"交叉核对记录不完整 {title}")
        core = CONTROL | {
            "guard",
            "media",
            "storage",
            "component",
            "entry",
            "environment",
            "make",
            "workflow",
            "npm",
            "text",
        }
        for p, lines in self.by_file.items():
            for x in lines:
                if interactive(p, x.kind):
                    require(self.ranges[p].get(x.start) or x.note, f"交互需逐项核对 {p}:{x.start}")
                if (
                    x.kind == "test"
                    or ("tests/" not in p and x.kind in core)
                    or (p.startswith("rust/src/") and x.kind in SYMBOLS)
                ):
                    require(x.ids or x.basis == "专用", f"未单列依据 {p}:{x.start} {x.kind}")
                if x.kind == "assert":
                    require(x.ids or x.basis in {"专用", "测试辅助"}, f"断言缺少用途 {p}:{x.start}")
        print(
            "Verified",
            len(self.files),
            "paths",
            len(self.rows),
            "features",
            len(self.channels),
            "WS behaviors",
            len(self.protocol),
            "native names",
        )


if __name__ == "__main__":
    ledger = Ledger(load())
    print(Counter(x.basis for lines in ledger.by_file.values() for x in lines))
    print("Review", Counter(k for p, k, _, _ in ledger.unclassified))
    (WORK / "review.json").write_text(
        json.dumps(ledger.unclassified, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(*[q for q in ledger.unclassified if q[0].startswith("backend/")][:20], sep="\n")
    ledger.verify()
