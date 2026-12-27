"""Validated report model. All presentation formats use the same rows and joins."""

from collections import Counter, defaultdict

from bindings import interactive
from catalog import DOMAINS, STATUS, WS, load, locations, paths, routes, source
from common import BASE, DOC, read, require
from evidence import Evidence
from ledger import Ledger, PUBLIC, group, table
from routes import EXTRA, MISSING_HTTP, shape, stock
from scan import REPOSITORY

GAPS = {STATUS[i] for i in (1, 2, 3, 6)}
GRADES = ["用例通过", "仅套件通过", "仅间接关联", "平台跳过", "未运行", "无直接测试"]
BATCHES = {"用例通过", "仅套件通过"}
PUBLIC_FILE = "backend/codex_rc/server/web.py"
RUST_WEB = "rust/src/web.rs"
STATUS_HINT = {
    "已实现": "在固定版本找到对应处理并核对必要边界，验证环境另列。",
    "部分实现": "有真实处理，但主线还有可观察差异。",
    "占位实现": "返回空值、不可用状态或显式拒绝。拒绝测试通过也不代表业务可用。",
    "未实现": "未找到该行为的实现。可能已有所在接口或共用组件。",
    "前端直接复用": "该项由共用前端独立完成，相关数据能否获得按对应后端条目核对。",
    "不适用": "历史或架构特例，原因见每条比对结论。",
    "待核实": "静态或运行证据不足以作实现判断，暂不算完成。",
}
GRADE_HINT = {
    "用例通过": "至少命中一个通过的具名用例或参数组。未承诺覆盖所有分支、平台或双端。",
    "仅套件通过": "只确认关联脚本或场景套件整体通过，未独立判定每个断言。",
    "仅间接关联": "仅有辅助代码、声明外位置或相关但未直接验证该行为的用例。",
    "平台跳过": "没有通过的直接用例，存在本环境跳过项。",
    "未运行": "有对应位置，本次没有可核实的运行记录。",
    "无直接测试": "未关联到针对该行为的测试位置，需补充断言。",
}


def joined(items):
    return ",".join(sorted(set(items)))


def appearance_observations(summary, items):
    """Expose post-merge browser observations without inflating the pinned test count."""
    checks = defaultdict(list)
    for row in summary["cases"]:
        key = row["id"]
        require(key in items, key)
        if row.get("skipped"):
            note = row["key"] + " 对应的终端页签隐藏，未验证保存"
        else:
            note = f"{row['key']} 单项提交通过主线模型校验，Rust 返回 HTTP {row['status']}，面板提示未确认保存，回读修订为 {row['revision']}"
        checks[key].append(note)
    codes = summary["status"]
    checks["F21-006"].append(
        f"提交同一过期修订，完整设置返回 HTTP {codes['stale_stock']}，仅省略两组菜单字段返回 HTTP {codes['stale_legacy']}，最终修订仍为 {summary['finalRevision']}"
    )
    require(all(items[k][9] != "已实现" for k in checks), "专项不兼容与实现状态矛盾")
    return {k: "。".join(checks[k]) for k in sorted(checks)}


def order_observations(cases, items):
    """Require the same two target configurations for each real browser input."""
    results = {}
    for key, gesture, label in (
        ("F21-030", "drag", "窄屏鼠标拖动"),
        ("F21-031", "keyboard", "桌面键盘换位"),
    ):
        group = [case for case in cases if case["gesture"] == gesture]
        require([x["targets"] for x in group] == [1, 2] and items[key][9] == "未实现", key)
        require(
            all(x["status"] == 405 and x["restored"] and x["unchanged"] and not x["stub"] for x in group), key
        )
        results[key] = (
            f"{label}在单目标、双目标各提交一次，均符合主线模型。Rust 返回 HTTP 405，"
            "没有占位标记。工作台按目标重读，恢复原顺序，持久偏好未变化。"
        )
    return results


def tally(values, keys):
    result = Counter(values)
    require(not result.keys() - set(keys), "出现未核实的统计值")
    return {k: result[k] for k in keys}


def grade(parts):
    states = {p[3] for p in parts}
    if not states:
        return GRADES[-1]
    if states & {"通过", "参数组通过"}:
        return GRADES[0]
    if "套件通过" in states:
        return GRADES[1]
    if "跳过" in states:
        return GRADES[3]
    if "间接关联" in states:
        return GRADES[2]
    require(states == {"未运行"}, str(states))
    return GRADES[4]


def context(ledger, p, i):
    # Point at a named definition, never copy source snippets into the delivery.
    for filename, _, start, _, handler, _, _ in ledger.main.values():
        if p == filename and i == start:
            return handler
    symbol = ledger.symbol(p, i)
    if symbol:
        return symbol.name
    return ""


def summaries(ledger):
    result = []
    for number, title, refs in table("migrations.psv", 3):
        n = int(number)
        unit = ledger.migrations[n]
        more = list(locations(12, refs))
        objects = [
            z.name
            for z in ledger.by_file[REPOSITORY]
            if z.kind == "sql" and unit.start <= z.start <= unit.end
        ]
        if n == 11:
            objects.extend(
                z.name for z in ledger.by_file[more[0][0]] if z.kind == "sql" and z.start == more[0][1]
            )
        if n == 15:
            objects.extend(
                z.name for z in ledger.by_file[more[0][0]] if z.kind == "sql" and 38 <= z.start < 60
            )
        if n == 14:
            objects = [o for o in objects if o != "audit_operation_"] + [
                "audit_operation_insert",
                "audit_operation_update",
            ]
        if n == 16:
            objects.extend(["target_credentials", "candidate_credentials", "target_passwords"])
        if n == 18:
            objects = [o for o in objects if o != "record_revoked_"] + [
                "record_revoked_" + v for v in ("users", "devices", "approved_bindings", "targets")
            ]
        locs = [f"{REPOSITORY}:{unit.start}-{unit.end}", *(f"{p}:{i}" for p, i in more)]
        require(objects and (unit.note or unit.ids), f"迁移 {n} 缺少对象或用途")
        result.append([number, title, ";".join(locs), joined(objects), joined(unit.ids), unit.note])
    require([int(r[0]) for r in result] == sorted(ledger.migrations), "迁移版本登记不符")
    return result


def interfaces(ledger):
    """Keep static declarations and executable behavior separate."""
    normal = stock()
    partial = {
        normal[shape(s["method"] + " " + s["path"])]: list(s["missing"]) for s in ledger.stubs["partial"]
    }
    # The registry describes route availability. Check payload compatibility separately.
    partial["GET /api/v2/appearance"] = ["读取旧版外观，尚无两组菜单字段与联读，见 F21-090"]
    partial["PUT /api/v2/appearance"] = [
        "隔离工作台只改主题实测 422，任一新增菜单字段均被拒，见 F21-001 和 APPEAR"
    ]
    for method in ("GET", "PATCH"):
        key = method + " /api/v2/targets/{target_id}/preferences"
        partial.setdefault(key, []).append("沿用目标内偏好，无 manualRanks 的回读与保留，见 F21-110")
    for item in ledger.stubs["websocket"]:
        partial["WS " + item["path"]] = item.get("missing", [])
    rows = []
    for key, unit in sorted(ledger.main.items()):
        p, _, n, _, handler, _, _ = unit
        verb, path = key.split(" ", 1)
        category = "WebSocket" if key in WS else "公开页面及资源" if key in PUBLIC else "HTTP v2"
        missing = ", ".join(partial.get(key, []))
        if key in PUBLIC:
            if path.startswith("/central/"):
                file, line, name, kind = RUST_WEB, 192, "asset", "缺少别名"
            else:
                number = 193 if path in {"/", "/login"} else 195 if "icons" in path else 194
                file, line, name, kind = RUST_WEB, number, "asset", "静态回退"
        elif key == "WS /api/v2/terminal":
            file, line, name, kind = "rust/src/stubs.rs", 145, "", "未启用"
        elif key in MISSING_HTTP:
            # This points at the generic fallback. Never manufacture a Rust handler or stub.
            file, line, name, kind = RUST_WEB, 278, "", "未注册"
            require(".fallback(get(asset))" in source(file)[line - 1], "请核对静态回退入口")
            missing = "未注册且未声明占位。原版单目标和跨目标手动排序均收到 405，见 ORDER"
        else:
            file, line, name, kind = ledger.rust[key]
            if key in WS:
                kind = "显式部分"
        require(ledger.by_route[key] and source(file)[line - 1].strip(), key)
        rows.append(
            [
                category,
                verb,
                path,
                joined(ledger.by_route[key]),
                f"{p}:{n}",
                handler,
                kind,
                f"{file}:{line}",
                name,
                missing,
            ]
        )
    extra = ledger.rust[EXTRA]
    mounts = [
        i for i, line in enumerate(source(PUBLIC_FILE), 1) if 'app.mount("/assets", PublicAssets(' in line
    ]
    require(len(mounts) == 1, "复核 /assets 挂载")
    mount = mounts[0]
    ids = ledger.ranges[PUBLIC_FILE][mount] | ledger.anchors[PUBLIC_FILE][mount]
    require(bool(ids), "挂载未关联")
    rows.append(
        [
            "静态挂载",
            "挂载",
            "/assets",
            joined(ids),
            f"{PUBLIC_FILE}:{mount}",
            "PublicAssets",
            "静态回退",
            RUST_WEB + ":195",
            "asset",
            "",
        ]
    )
    verb, path = EXTRA.split()
    rows.append(
        [
            "Rust 扩展",
            verb,
            path,
            "",
            "",
            "",
            "扩展注册",
            f"{extra[0]}:{extra[1]}",
            extra[2],
            "仅 Rust，未计入主线",
        ]
    )
    require(sum(r[0] == "HTTP v2" for r in rows) == BASE["operations"], "接口条数不符")
    return rows


def controls(ledger):
    rows = []
    for (chan, kind), (direction, features, note, refs) in ledger.channels.items():
        source_type = "契约类型" if kind in ledger.messages[chan] else "控制或传输"
        rows.append([chan, source_type, direction, kind, joined(features), note, refs])
    return rows


def protocols(ledger):
    uses = defaultdict(lambda: defaultdict(list))
    for p, entries in ledger.by_file.items():
        for x in entries:
            if x.kind == "rpc":
                uses[x.name][paths()[p]].append(f"{p}:{x.start}")
    return [
        [name, kind, joined(ids), note, ";".join(uses[name]["main"]), ";".join(uses[name]["rust"])]
        for name, (kind, ids, note) in ledger.protocol.items()
    ]


def review_checks(ledger):
    require(len(ledger.ids) == len(ledger.rows), "编号不唯一")
    for row in ledger.rows:
        code, status = row[0], row[9]
        if status == STATUS[4]:
            require(row[5] == "-" and not list(routes(row)), f"{code} 主线有服务端依赖，复核直接复用判断")
        if status in {STATUS[0], STATUS[4]}:
            for key in routes(row):
                require(
                    key not in MISSING_HTTP
                    and (key not in ledger.rust or ledger.rust[key][3] not in ("明确拒绝", "占位响应")),
                    f"{code} 完整实现依赖未注册或占位操作 {key}",
                )
        if status in STATUS[:4]:
            require(row[10] != "-", f"{code} 标明实现或已检查的相关 Rust 入口")
    for p in ledger.files:
        require(not any(c in p for c in "\r\n\t"), "文件名需要人工复查")


class Report:
    def __init__(self):
        l = self.ledger = Ledger(load())
        l.verify()
        review_checks(l)
        self.proof = Evidence(l)
        self.rows = l.rows
        self.by_id = {r[0]: r for r in self.rows}
        self.observations = appearance_observations(self.proof.results["appearanceCompatibility"], self.by_id)
        self.order_observations = order_observations(self.proof.results["supplementary"]["order"], self.by_id)
        self.findings = list(table("findings.psv", 6))
        self.open = list(table("pending.psv", 5))
        self.blockers = defaultdict(list)
        for area, title, refs, why, what in self.open:
            for code in group(refs, l.ids):
                self.blockers[code].append(title)
        self.migrations = summaries(l)
        self.plan = list(table("priorities.psv", 6))
        self.priority = {}
        previous = set()
        for code, title, domains, depends, _, _ in self.plan:
            require(code not in previous, code)
            if depends != "-":
                group(depends, previous)
            previous.add(code)
            for key in group(domains, DOMAINS.keys()):
                require(key not in self.priority, f"重复优先级 {key}")
                self.priority[key] = code
        require(self.priority.keys() == DOMAINS.keys(), "迁移次序遗漏领域")
        self.routes = interfaces(l)
        self.channels = controls(l)
        self.protocol = protocols(l)
        self.source_info = {}
        self.meta = {}
        self.case_refs = {}
        for row in self.rows:
            code = row[0]
            overall, proof = self.proof.features[code]
            require(overall == grade(proof), code)
            main = [r for r in proof if paths()[r[0]] == "main"]
            rs = [r for r in proof if paths()[r[0]] == "rust"]
            self.meta[code] = [overall, grade(main), grade(rs), self.priority[code[:3]]]
            self.case_refs[code] = [
                [
                    p,
                    i,
                    run,
                    outcome,
                    reverse,
                    self.proof.limits.get((code, p, self.proof.origin(p, i)), ("", ""))[1],
                ]
                for p, i, run, outcome, why, reverse in proof
            ]
            for col in (4, 5, 10):
                for p, i in locations(col, row[col]):
                    self.add_source(p, i)
            for p, i, run, outcome, why, reverse in proof:
                require(not run or set(run.split("+")) <= self.proof.runs.keys(), f"未登记的验证批次 {run}")
                self.add_source(p, i, True)
        self.file_ids = defaultdict(set)
        for p, entries in l.by_file.items():
            for unit in entries:
                self.file_ids[p].update(unit.ids)
            for block in (l.anchors[p], l.ranges[p]):
                for features in block.values():
                    self.file_ids[p].update(features)
        self.stats = self.statistics()

    def add_source(self, p, i, test=False):
        key = f"{p}:{i}"
        if key not in self.source_info:
            item = self.ledger.symbol(p, i, only_test=True) if test else None
            self.source_info[key] = item.name if item else context(self.ledger, p, i)

    def statistics(self):
        l = self.ledger
        stats = {
            "main": BASE["main"],
            "rust": BASE["rust"],
            "features": len(self.rows),
            "status": tally((r[9] for r in self.rows), STATUS),
            "gaps": sum(r[9] in GAPS for r in self.rows),
            "test": {
                name: tally((v[i] for v in self.meta.values()), GRADES)
                for i, name in enumerate(["all", "main", "rust"])
            },
            "domain": {},
            "files": {},
            "units": {},
            "counts": {},
            "basis": {},
        }
        for key in DOMAINS:
            rows = [r for r in self.rows if r[0].startswith(key + "-")]
            stats["domain"][key] = {
                "name": DOMAINS[key],
                "priority": self.priority[key],
                "all": len(rows),
                "status": tally((r[9] for r in rows), STATUS),
                "gaps": sum(r[9] in GAPS for r in rows),
                "test": tally((self.meta[r[0]][0] for r in rows), GRADES),
            }
        stats["http"] = dict(Counter(r[6] for r in self.routes if r[0] == "HTTP v2"))
        stats["httpPaths"] = len({r[2] for r in self.routes if r[0] == "HTTP v2"})
        stats["ws"] = {
            key: {"types": len(l.messages[key]), "records": sum(c[0] == key for c in l.channels)}
            for key in sorted(l.messages)
        }
        stats["native"] = dict(Counter(t[1] for t in self.protocol))
        stats["open"] = len(self.open)
        stats["findings"] = len(self.findings)
        stats["migrations"] = len(self.migrations)
        stats["registered"] = self.proof.results["definitions"]
        stats["unclassified"] = len(l.unclassified)
        stats["bindingRanges"] = sum(len(read(f).splitlines()) for f in (DOC / "bindings").glob("*.psv"))
        stats["exceptions"] = len(list(table("exclusions.psv", 4)))
        for label, filtered in [
            ("main", [p for p in l.files if paths()[p] == "main"]),
            ("rust", [p for p in l.files if paths()[p] == "rust"]),
            *(
                (k, [p for p in l.files if p.startswith(k)])
                for k in ("backend/", "frontend/src/", "tests/", "frontend/tests/")
            ),
        ]:
            counts = Counter(x.kind for p in filtered for x in l.by_file[p])
            stats["files"][label] = len(filtered)
            stats["counts"][label] = dict(sorted(counts.items()))
            stats["units"][label] = sum(counts.values())
            stats["basis"][label] = dict(
                sorted(Counter(x.basis for p in filtered for x in l.by_file[p]).items())
            )
        all_items = [x for entries in l.by_file.values() for x in entries]
        stats["totalUnits"] = len(all_items)
        stats["totalFiles"] = len(l.files)
        stats["rules"] = dict(sorted(Counter(x.basis for x in all_items).items()))
        stats["kinds"] = dict(sorted(Counter(x.kind for x in all_items).items()))
        stats["direct"] = sum(bool(x.ids) for x in all_items)
        stats["assertionsWithIDs"] = sum(bool(x.ids) for x in all_items if x.kind == "assert")
        stats["testsWithIDs"] = sum(bool(x.ids) for x in all_items if x.kind == "test")
        stats["controls"] = dict(
            sorted(
                Counter(x.kind for p, ls in l.by_file.items() for x in ls if interactive(p, x.kind)).items()
            )
        )
        stats["explicitControlBindings"] = sum(
            bool(l.ranges[p].get(x.start))
            for p, ls in l.by_file.items()
            for x in ls
            if interactive(p, x.kind)
        )
        require(stats["files"]["main"] == BASE["files"], "主线文件数异常")
        require(stats["httpPaths"] == BASE["paths"], "HTTP 路径数异常")
        require(len(all_items) == sum(stats["rules"].values()), "单元汇总异常")
        return stats
