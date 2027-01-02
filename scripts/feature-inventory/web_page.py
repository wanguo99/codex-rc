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
from upgrade import COMMIT_HEAD, CHANGE_HEAD, DELTA_HEAD, SUPPORT_HEAD


def view(title, note, head, rows, filters=(), refs=(), wide=()):
    return dict(title=title, note=note, head=head, rows=list(rows), filters=filters, refs=refs, wide=wide)


def main_checks(r):
    """Link supplementary observations without adding them to product test totals."""
    result = r.proof.results
    batches = {
        "STAMP": [result["predecessor"]["id"]],
        "DRAFT": ["F21-042", "F22-035"],
        "PAGING": ["F21-030", "F22-036"],
        "TIMEOUT": [case["id"] for case in result["supplementary"]["timeout"]],
        "LIMIT": [case["id"] for case in result["supplementary"]["limits"]],
        "UPGRADE": ["F24-143", "F24-145", "F24-147", "F24-148", "F24-151"],
    }
    checks = {}
    for code, features in batches.items():
        require(r.proof.runs[code][2] == "通过", f"补充验证状态变化 {code}")
        for feature in dict.fromkeys(features):
            require(feature in r.by_id, f"补充验证编号未知 {feature}")
            checks.setdefault(feature, []).append(code)
    return checks


def payload(r):
    api = [row for row in r.routes if row[0] == "HTTP v2"]
    others = [row for row in r.routes if row[0] != "HTTP v2"]
    runs = [[key, *record] for key, record in r.proof.runs.items()]
    tests = list(case_rows(r))
    files = list(file_rows(r))
    u = r.upgrade
    baseline = u.stats["previousMain"][:8] + " → " + u.key
    tables = {
        "http": view(
            "HTTP v2",
            "手动排序未注册，实测返回 405。外观写入虽已注册，新版页面仍收到 422。显式部分按 Rust 自报分类，具体差异见逐项记录。",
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
            f"{r.stats['direct']:,} 个单元关联功能编号，其余登记共用或独立用途。明细见 code-units.csv.gz。旧版清单与工具在「盘点资料」中单列。",
            FILE_HEAD,
            files,
            [(0, "全部基线"), (2, "全部文件类别")],
            [11],
            [1, 4, 10, 11, 12, 13],
        ),
        "commits": view(
            "主线提交",
            f"{baseline}。主线提交已合并进后端开发分支。按 Git 顺序列出实际行为与记录，历史部署和本轮验证分开。",
            COMMIT_HEAD,
            u.commits,
            [(1, "全部提交类别")],
            [4],
            [3, 4, 5, 6],
        ),
        "changes": view(
            "变更文件",
            f"{baseline}。按文件名、提交号或功能编号搜索。每个文件列出主要功能，完整的源码关联见文件核销。",
            CHANGE_HEAD,
            u.changes,
            [(1, "全部变动"), (2, "全部分组")],
            [3],
            [0, 3, 4, 5, 7, 8],
        ),
        "delta": view(
            "功能变化",
            f"{baseline}。按新增、Rust 判定、行为、评审和依据的顺序归类，每个编号只计一次。原流程和验收条件仅在变化时列出。",
            DELTA_HEAD,
            u.delta,
            [(1, "全部变化"), (4, "全部实现状态")],
            [0],
            [5, 6, 7, 8, 9, 10, 11],
        ),
        "support": view(
            "盘点资料",
            "同步前已有的清单和工具按 Git 对象单列，避免把旧报告中的产品描述再次当作实现。",
            SUPPORT_HEAD,
            u.support,
            [(1, "全部资料类型")],
            [],
            [0, 2, 3],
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
        observations=r.observations,
        orderObservations=r.order_observations,
        mainChecks=main_checks(r),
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
