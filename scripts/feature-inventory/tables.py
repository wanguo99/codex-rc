"""Excel-friendly, reproducible exports. Never export parser snippets or fixture values."""

from collections import Counter
import csv
import gzip
import io
import re

from catalog import DOMAINS, FIELDS, locations, paths
from common import BASE, files, require
from evidence import suite
from report_data import GAPS, joined

INTERFACE_HEAD = [
    "范围",
    "方法",
    "路径",
    "功能编号",
    "主线位置",
    "主线处理器",
    "Rust 路由分类",
    "Rust 位置",
    "Rust 处理器或占位值",
    "Rust 声明缺项与实测或源码差异",
]
CHANNEL_HEAD = ["通道", "类别", "方向", "消息或控制", "功能编号", "行为与约束", "源码与契约位置"]
PROTOCOL_HEAD = ["原生名称", "类别", "功能编号", "职责", "主线使用点", "Rust 新增文件使用点"]
MIGRATION_HEAD = ["迁移版本", "变更", "主线位置", "涉及对象", "功能编号", "保留或排除原因"]
CASE_HEAD = [
    "版本",
    "批次",
    "位置",
    "用例或注册标题",
    "静态结束行",
    "展开数",
    "本轮结果",
    "依据",
    "功能编号",
    "核销方式",
    "独立用途",
    "关联限制",
]
FILE_HEAD = [
    "基线",
    "仓库相对路径",
    "文件类别",
    "审核领域",
    "归类说明",
    "提取单元",
    "关联功能单元",
    "独立用途及共用单元",
    "登记用例",
    "断言",
    "单元分类",
    "关联功能",
    "主线 Git blob",
    "Rust Git blob",
]
UNIT_HEAD = [
    "序号",
    "基线",
    "路径",
    "起始行",
    "结束行",
    "单元类型",
    "外围符号",
    "名称",
    "补充",
    "归类依据",
    "功能编号",
    "文件类别",
    "审核领域",
    "独立用途或共用说明",
]
LINK_HEAD = ["编号", "功能名", "测试来源", "位置", "用例或外围符号", "批次", "本轮结果", "依据", "来源方式"]
FEATURE_HEAD = [
    "编号",
    "功能域",
    *FIELDS[1:],
    "综合测试",
    "主线及共享前端测试",
    "Rust 专项测试",
    "测试结果明细",
    "迁移次序",
    "需补齐或核实",
    "关联专项",
]
OPEN_HEAD = ["类别", "编号", "功能名", "Rust 状态", "测试状态", "待核实", "后续检查"]
GAP_HEAD = [
    "次序",
    "前置组",
    "编号",
    "功能域",
    "功能名",
    "Rust 状态",
    "差距",
    "Rust 已检查位置",
    "接口与协议",
    "Rust 专项测试",
    "验收条件",
]
FILTER_KINDS = {
    "config",
    "config-key",
    "cli",
    "dispatch",
    "option",
    "hook",
    "worker",
    "entry",
    "environment",
    "npm",
    "make",
    "workflow",
    "sql",
    "migration",
    "event-name",
    "guard",
    "component",
    "storage",
    "media",
    "text",
    "event",
    "control",
    "network",
}
VERSION = {"main": "主线", "rust": "Rust 增量"}
BAD_CELL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
REDACT = re.compile(
    r"(?:/home/[^/ ]+/|/Users/[^/ ]+/|(?i:[A-Z]:\\Users\\|-----BEGIN .*PRIVATE|(?:^|[^\w])(?:sk-|ghp_)[\w-]{15,})|[A-Za-z0-9+/=]{70,})"
)
SAFE_SYMBOL = re.compile(r"^[\w.$#:@›<>{}\- \[\]]{1,170}$")


def value(v):
    if isinstance(v, int):
        return v
    s = str(v)
    require(len(s) < 32767, "单元格超出 Excel 字符限制，请拆分")
    require(not BAD_CELL.search(s) and "\t" not in s, "导出数据存在控制字符")
    require(not REDACT.search(s), "导出内容疑似含个人路径或长值")
    if s.lstrip().startswith(("=", "-", "+", "@", "＝", "＋", "－", "＠")):
        return "'" + s
    return s


def csv_bytes(header, rows, compress=False, *, cell=value):
    buf = io.BytesIO()
    binary = gzip.GzipFile(fileobj=buf, mode="wb", filename="", mtime=0, compresslevel=6) if compress else buf
    text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
    # LF avoids carriage-return noise in Git. The BOM is intentional for Excel.
    out = csv.writer(text, lineterminator="\n")
    out.writerow(header)
    for row in rows:
        require(len(row) == len(header), f"CSV 宽度异常 {header[0]}")
        out.writerow([cell(v) for v in row])
    text.flush()
    text.detach()
    if compress:
        binary.close()
    return buf.getvalue()


def feature_rows(r):
    for row in r.rows:
        code = row[0]
        values = row[1:].copy()
        for col in (4, 5, 10):
            refs = []
            for p, ln in locations(col, row[col]):
                label = f"{p}:{ln}"
                symbol = r.source_info[label]
                refs.append(label + (f" ({symbol})" if symbol else ""))
            values[col - 1] = "; ".join(refs) or "无对应位置"
        values[11] = "; ".join(f"{p}:{i}" for p, i, *_ in r.case_refs[code]) or "无对应位置"
        overall, main, rs, stage = r.meta[code]
        links = [
            f"{p}:{i} {runner or '无批次'} {result}"
            + ("（反查）" if reverse else "")
            + (" · " + limit if limit else "")
            for p, i, runner, result, reverse, limit in r.case_refs[code]
        ]
        yield [
            code,
            DOMAINS[code[:3]],
            *values,
            overall,
            main,
            rs,
            "; ".join(links) or "无直接测试",
            stage,
            "是" if row[9] in GAPS else "否",
            "、".join(r.blockers[code]),
        ]


def link_rows(r):
    for row in r.rows:
        code = row[0]
        for p, i, runner, outcome, note, reverse in r.proof.features[code][1]:
            key = f"{p}:{i}"
            yield [
                code,
                row[1],
                VERSION[paths()[p]],
                key,
                r.source_info[key],
                runner,
                outcome,
                note,
                "按登记用例反查" if reverse else "功能引用",
            ]


def open_rows(r):
    for area, title, codes, why, what in r.open:
        for code in codes.split(","):
            row = r.by_id[code]
            yield [area, code, row[1], row[9], r.meta[code][0], title + "。" + why, what]
    for row in r.rows:
        code = row[0]
        grade = r.meta[code][0]
        if grade != "用例通过" or row[9] == "待核实":
            yield [
                "逐项证据",
                code,
                row[1],
                row[9],
                grade,
                "没有能独立归因的通过用例，详见测试关联表和核查记录",
                row[13],
            ]


def case_rows(r):
    for p, units in r.ledger.by_file.items():
        for x in units:
            if x.kind != "test":
                continue
            ref = f"{p}:{x.start}"
            runner, outcome, note = r.proof.at(p, x.start)
            require(suite(p) in runner.split("+"), ref)
            yield [
                VERSION[paths()[p]],
                runner,
                ref,
                x.name,
                x.end,
                r.proof.expanded.get(ref, 1),
                outcome,
                note,
                joined(x.ids),
                x.basis,
                x.note,
                "；".join(
                    f"{code} {scope} · {reason}"
                    for code in sorted(x.ids)
                    if (code, p, x.start) in r.proof.limits
                    for scope, reason in [r.proof.limits[code, p, x.start]]
                ),
            ]


def file_rows(r):
    main, rs = (files(BASE[k]) for k in ("main", "rust"))
    for p, (category, domains, why) in sorted(r.ledger.files.items()):
        items = r.ledger.by_file[p]
        counts = Counter(x.kind for x in items)
        related = sum(bool(x.ids) for x in items)
        types = ", ".join(f"{key} {counts[key]}" for key in sorted(counts))
        yield [
            VERSION[paths()[p]],
            p,
            category,
            domains,
            why,
            len(items),
            related,
            len(items) - related,
            counts["test"],
            counts["assert"],
            types,
            joined(r.file_ids[p]),
            main.get(p, ""),
            rs.get(p, ""),
        ]


def names(x):
    # Keep declarations, identifiers and method names. Omit literal arguments, header
    # values, fixture expressions and text bodies, even if they are just examples.
    name, owner = x.name, x.owner
    if x.kind == "text":
        name = x.name if x.name in ("title", "aria-label", "placeholder", "alt") else "文字"
    if x.kind in {
        "call",
        "binding",
        "field",
        "lambda",
        "hook",
        "storage",
        "interpolation",
        "network",
        "style",
    }:
        if not SAFE_SYMBOL.fullmatch(name):
            name = "表达式"
    if owner and not SAFE_SYMBOL.fullmatch(owner):
        owner = "见测试或外围符号"
    if REDACT.search(name) or BAD_CELL.search(name):
        name = "见源码位置"
    detail = x.detail if x.kind in ("sql", "environment", "manifest", "config", "option", "dispatch") else ""
    if detail and not SAFE_SYMBOL.fullmatch(detail):
        detail = ""
    return owner, name, detail


def unit_rows(r, selected=False):
    serial = 0
    for p, units in r.ledger.by_file.items():
        side = paths()[p]
        category, domains, reason = r.ledger.files[p]
        for x in units:
            serial += 1
            if selected and (x.kind not in FILTER_KINDS or "tests/" in p):
                continue
            yield [
                serial,
                VERSION[side],
                p,
                x.start,
                x.end,
                x.kind,
                *names(x),
                x.basis,
                joined(x.ids),
                x.category or category,
                domains,
                x.note,
            ]
    require(serial == r.stats["totalUnits"], "单元总数不符")


def gap_rows(r):
    for priority, _, domains, dependencies, _, _ in r.plan:
        for key in domains.split(","):
            for row in r.rows:
                if row[0][:3] != key or row[9] not in GAPS:
                    continue
                refs = "; ".join(f"{p}:{i}" for p, i in locations(10, row[10]))
                yield [
                    priority,
                    "起点" if dependencies == "-" else dependencies,
                    row[0],
                    DOMAINS[key],
                    row[1],
                    row[9],
                    row[11],
                    refs,
                    row[6],
                    r.meta[row[0]][2],
                    row[13],
                ]


def datasets(r):
    return {
        "features.csv": (FEATURE_HEAD, feature_rows(r)),
        "gaps.csv": (GAP_HEAD, gap_rows(r)),
        "files.csv": (FILE_HEAD, file_rows(r)),
        "tests.csv": (CASE_HEAD, case_rows(r)),
        "evidence.csv": (LINK_HEAD, link_rows(r)),
        "interfaces.csv": (INTERFACE_HEAD, r.routes),
        "websocket.csv": (CHANNEL_HEAD, r.channels),
        "protocol.csv": (PROTOCOL_HEAD, r.protocol),
        "controls.csv": (UNIT_HEAD, unit_rows(r, True)),
        "migrations.csv": (MIGRATION_HEAD, r.migrations),
        "open.csv": (OPEN_HEAD, open_rows(r)),
        "code-units.csv.gz": (UNIT_HEAD, unit_rows(r)),
    }
