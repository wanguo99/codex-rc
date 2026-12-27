"""Single-file browser report. No external fonts, scripts, source lookups or telemetry."""

import json
from catalog import PREFIX, STATUS
from common import HERE, read, require
from comparison_reports import payload as comparison_payload
from report_data import GAPS, GRADE_HINT, STATUS_HINT
from tables import (
    FEATURE_HEAD,
    CASE_HEAD,
    FILE_HEAD,
    INTERFACE_HEAD,
    CHANNEL_HEAD,
    PROTOCOL_HEAD,
    MIGRATION_HEAD,
    file_rows,
    case_rows,
    REDACT,
)


def view(title, note, head, rows, filters=(), refs=(), wide=()):
    return dict(title=title, note=note, head=head, rows=list(rows), filters=filters, refs=refs, wide=wide)


def payload(r):
    api = [row for row in r.routes if row[0] == "HTTP v2"]
    others = [row for row in r.routes if row[0] != "HTTP v2"]
    runs = [[key, *record] for key, record in r.proof.runs.items()]
    tests = list(case_rows(r))
    files = list(file_rows(r))
    tables = {
        "http": view(
            "HTTP v2",
            "注册仅表示存在处理入口。显式部分按 Rust 声明的缺项列出，具体行为以对应功能为准。",
            INTERFACE_HEAD,
            api,
            [(1, "全部方法"), (6, "全部路由分类")],
            [3],
            [2, 3, 9],
        ),
        "public": view(
            "公开与扩展",
            "主线公开页面与资源、工作台事件和独立终端通道以及 Rust 独有的 macOS 登记入口，均在 HTTP v2 操作分母之外。",
            INTERFACE_HEAD,
            others,
            [(0, "全部入口"), (6, "全部路由分类")],
            [3],
            [2, 3, 9],
        ),
        "ws": view(
            "WebSocket",
            "含事件、终端的声明消息，以及握手、关闭、心跳和二进制等控制行为。每条记录列明方向与限制。",
            CHANNEL_HEAD,
            r.channels,
            [(0, "全部通道"), (1, "全部类别")],
            [4],
            [4, 5, 6],
        ),
        "native": view(
            "原生协议",
            "此表按原生方法、通知、请求和特殊标记去重。使用点包含检查脚本，出现名称只能证明有该处引用。",
            PROTOCOL_HEAD,
            r.protocol,
            [(1, "全部类别")],
            [2],
            [2, 3, 4, 5],
        ),
        "db": view(
            "数据库迁移",
            "按主线执行顺序列出迁移，包含历史保留结构。Rust 新建独立数据库，不能由结构相似推断旧数据可接管。",
            MIGRATION_HEAD,
            r.migrations,
            [],
            [4],
            [2, 3, 4, 5],
        ),
        "files": view(
            "文件核销",
            "文件类别和用途覆盖两个固定版本。按文件名、领域或编号检索。代码单元的行号、归属及排除理由见同目录 code-units.csv.gz。",
            FILE_HEAD,
            files,
            [(0, "全部基线"), (2, "全部文件类别")],
            [11],
            [1, 4, 10, 11, 12, 13],
        ),
        "runs": view(
            "验证批次",
            "按环境区分主线、共用工作台与 Rust 专项。Linux 原生测试使用隔离目标，Windows 与 macOS 尚无实机结论。",
            ["批次", "范围", "环境", "结果", "命令或方法", "证据与限制"],
            runs,
            [(1, "全部范围"), (3, "全部结果")],
            [],
            [4, 5],
        ),
        "checks": view(
            "交叉核查",
            "文档、声明、旧行为、测试标题和当前实现须分别核实。每一处差异列明依据和取舍。",
            ["类别", "功能编号", "主题", "文档、声明或测试", "现有行为与判定", "依据位置"],
            r.findings,
            [(0, "全部类别")],
            [1],
            [1, 3, 4, 5],
        ),
        "pending": view(
            "待核实",
            "这里集中列出需要特定环境或专项复验的场景。所有缺少具名通过用例的编号可在功能清单按测试结果筛选。",
            ["类别", "场景", "功能编号", "仍缺少的证据", "验收方式"],
            r.open,
            [(0, "全部类别")],
            [2],
            [2, 3, 4],
        ),
        "tests": view(
            "用例登记",
            "按源文件中的注册位置统计。编号含直接引用和反向关联，展开看关联限制。用例通过只代表该用例自身的断言成立。脚本型场景另见验证批次。",
            CASE_HEAD,
            tests,
            [(1, "全部批次"), (6, "全部运行结果")],
            [8],
            [2, 3, 8, 10, 11],
        ),
    }
    return dict(
        day=r.proof.results["day"],
        stats=r.stats,
        status=STATUS_HINT,
        grade=GRADE_HINT,
        meta=r.meta,
        prefix=PREFIX,
        gaps=[s for s in STATUS if s in GAPS],
        featureHead=FEATURE_HEAD,
        comparison=comparison_payload(r.comparison),
        rows=r.rows,
        names=r.source_info,
        cases=r.case_refs,
        plan=r.plan,
        special={k: v for k, v in sorted(r.blockers.items()) if v},
        batches={key: record[1] for key, record in r.proof.runs.items()},
        tables=tables,
    )


def render(r):
    data = json.dumps(payload(r), ensure_ascii=False, separators=(",", ":"))
    require(not REDACT.search(data), "检查网页数据的路径或敏感值")
    data = data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    page = read(HERE / "template.html")
    for token, body in [
        ("/* CONTENT:CSS */", read(HERE / "page.css")),
        ("/* CONTENT:JS */", read(HERE / "page.js")),
        ("<!-- CONTENT:DATA -->", data),
    ]:
        require(page.count(token) == 1, "检查模板插槽 " + token)
        page = page.replace(token, body)
    return page
