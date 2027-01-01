"""Chinese reading views derived from the book, API links and empirical evidence."""

from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

from book import ranges
from contracts import DOMAINS, TOOLS, lines, require
from ledger import CATEGORIES
from linkage import common_refs, SUMMARY, ACTIONS
from proof import SUITES, asserted
from snapshot import BASE

OVERVIEW = dict(line.split(" ", 1) for line in lines(TOOLS / "overview.txt"))
require(list(OVERVIEW) == list(DOMAINS), "Missing domain introductions")


def esc(value):
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "&#124;")
        .replace("`", "&#96;")
        .replace("\n", " ")
    )


def refs(values, prefix=""):
    def name(ref):
        path, sep, pos = ref.partition(":")
        if prefix == "short":
            path = Path(path).stem
        else:
            path = path.removeprefix(prefix)
        return path + sep + pos

    return " ".join(f"`{name(r)}`" for r in values) or "—"


def compact(ids):
    return "、".join(ranges(ids)) or "—"


def codes(values, root="../"):
    return " ".join(f"[{i}]({root}api-mapping.md#{i.lower()})" for i in values)


def text(items):
    return "\n".join(v.rstrip() for v in items).strip() + "\n"


def area(entries):
    landed = sum(bool(e["transport"]) for e in entries)
    cached = sum(bool(e["requires"]) and not e["transport"] for e in entries)
    return (len(entries), landed, cached, len(entries) - landed - cached)


def domain_page(key, entries):
    parts = [
        f"# {key} {DOMAINS[key]}",
        "",
        OVERVIEW[key],
        "",
        "[总表](../README.md) · [主线变化](../changes.md) · [菜单入口](../menu.md) · [接口对照](../api-mapping.md) · [源码索引](../sources.md) · [证据索引](../checks.md) · [范围及例外](../residuals.md)",
        "",
        "本页按界面位置分组。编号分别对应操作、判断、自动行为或保留路径。源码用产品文件短名和原始行号定位，完整路径见源码索引。接口点击后可查看 Python 实现和服务端测试。",
        "",
        "“处理”包含发起和结果处理，也可能只在失败、刷新或核对时发生。“上游”标出已有数据或权限来源。“示例”不代表页面发起请求。测试编号可在证据索引查到实际执行位置。",
        "",
    ]
    groups = [(screen, list(block)) for screen, block in groupby(entries, key=lambda e: e["screen"])]
    parts.extend(["| 入口范围 | 位置 | 条数 |", "|---|---|---:|"])
    for screen, group in groups:
        low, high = group[0]["id"], group[-1]["id"]
        label = low if low == high else low + "–" + high
        parts.append(f"| [{label}](#s{low[-3:]}) | {esc(screen)} | {len(group)} |")
    for screen, group in groups:
        parts.extend(["", f'<a id="s{group[0]["id"][-3:]}"></a>', "", f"## {esc(screen)}", ""])
        common = set()
        for field, tag in (("when", "前提"), ("access", "范围与权限"), ("otherwise", "例外")):
            if len(group) > 1 and len({e[field] for e in group}) == 1:
                parts.extend([f"**{tag}**　{esc(group[0][field])}", ""])
                common.add(field)
        headings = ["编号与触发", "行为及结果"]
        if len(common) < 3:
            headings.append("条件、权限及例外")
        headings += ["前端及接口", "验证"]
        parts.extend(["| " + " | ".join(headings) + " |", "|" + "---|" * len(headings)])
        for e in group:
            label = esc(e["name"])
            result = f"**{label}**<br>{esc(e['result'])}"
            if e["boundary"]:
                result += f"<br>**{e['scope']}**　{esc(e['boundary'])}"
            case = e["id"]
            row = [f'<a id="{case.lower()}"></a>`{case}`<br>{esc(e["trigger"])}', result]
            details = [
                f"{tag}　{esc(e[f])}"
                for f, tag in (("when", "前提"), ("access", "范围"), ("otherwise", "例外"))
                if f not in common
            ]
            if details:
                row.append("<br>".join(details))
            code = [refs(e["sources"], "short")]
            for slot, tag in (("transport", "处理"), ("requires", "上游"), ("examples", "示例")):
                if e[slot]:
                    code.append(tag + " " + codes(e[slot]))
            if len(code) == 1:
                code.append("无 RC 接口")
            row.append("<br>".join(code))
            evidence = e["verification"]
            status = evidence["status"]
            if status == "驱动通过":
                status += " · " + "、".join(evidence["driver"])
            row.append(
                status
                + "<br>"
                + " ".join(f"[{t}](../checks.md#{t.lower()})" for t in evidence["tests"] + evidence["python"])
            )
            parts.append("| " + " | ".join(row) + " |")
    return text(parts)


def source_page(catalog):
    parts = [
        "# 源码索引",
        "",
        "[返回总表](README.md) · [逐段记录](source-ledger.jsonl)",
        "",
        "路径从 `frontend/` 起算。短名供分域清单查找，测试文件以完整路径为准。每个文件在核销记录里有一条 file，随后是职责分组和按原始坐标切出的移除区间。PNG 整体作为一个二进制区间。",
        "",
    ]
    for kind, title in CATEGORIES.items():
        section = [(path, b) for path, b in catalog.items() if b["file"]["kind"] == kind]
        parts += [
            "",
            f"## {title}（{len(section)}）",
            "",
            "| 短名 | 文件 | 行或区间 | 职责段 | 移除段 | 用途与关联域 |",
            "|---|---|---:|---:|---:|---|",
        ]
        for path, b in section:
            info = b["file"]
            domains = " ".join(info["domains"])
            label = b["groups"][1]["reason"]
            parts.append(
                f"| `{Path(path).stem}` | `{path[9:]}` | {info['lines']} | {len(b['groups'])} | {len(b['cuts'])} | {esc(label)}<br>{domains} |"
            )
    return text(parts)


def api_page(api):
    dispatch = defaultdict(list)
    for row in api:
        for ref in row.get("calls", []):
            dispatch[ref].append(row["id"])
    multiple = {ref: labels for ref, labels in dispatch.items() if len(labels) > 1}
    wrappers = [item.split(" ", 2) for item in lines(TOOLS / "requests.txt") if " - " in item]
    parts = [
        "# Web 到 Python 的接口对照",
        "",
        "[分域清单](README.md) · [入口与反查索引](api-index.jsonl) · [测试位置](checks.md) · [v2 接口契约](../api-v2.json) · [事件契约](../events-v2.json)",
        "",
        "上面两项契约链接指向本分支相邻文件。原始行号和顺序以 `$lab/original/docs/` 的固定提交副本为准。沿用初版按路径和方法分配的编号。本次新增的 `PATCH /api/v2/session-order` 使用 H114，旧编号不移动。每个 H 号对应一个 HTTP 操作，E 和 T 分别属于工作台与终端通道。P 号补充页面和静态入口。生成类型只用来交叉核对，不作为页面发起过请求的依据。",
        "",
        "“处理”收录读取、发送或处理结果的入口，包含有条件的后续回读。“上游”表示进入前已取得的信息，同一编号再次请求时可同时出现。二者的全部原始编号和测试编号保存在机器索引里。",
        "",
        "“观测”记录合成浏览器发出的 HTTP 请求或建立通道的迹象。Y 号只证明对应 Python 处理函数被调用，同一函数挂载多个路径或处理多种消息时记录共享。消息的具体分派、约束与结果须结合逐项用例和实现行号核对。",
        "",
        "浏览器路径从 `frontend/` 起算。Python 路径从 `backend/codex_rc/` 起算，`scripts/` 从仓库根目录起算。箭头 ↑ 表示浏览器上行，↓ 表示服务端下行。",
        "",
    ]
    labels = {"H": "HTTP 操作", "E": "工作台 WebSocket", "T": "终端 WebSocket", "P": "页面与公共资源"}
    for prefix, title in labels.items():
        rows = [row for row in api if row["id"][0] == prefix]
        parts.extend(
            [
                f"## {title}",
                "",
                "| 编号 | 路由或消息 | 归属 | 处理 | 上游 | 示例 |",
                "|---|---|---|---:|---:|---:|",
            ]
        )
        for row in rows:
            key = row["id"]
            name = row["transport"][0] if prefix == "H" else row["behavior"].split()[0]
            parts.append(
                f"| [{key}](#{key.lower()}) | `{name}` | {row['kind']} | {len(row['direct'])} | {len(row['upstream'])} | {len(row['examples'])} |"
            )
        parts.append("")
    parts.extend(
        [
            "## 从调用表达式反查",
            "",
            f"静态索引核对 {len(dispatch) + len(wrappers) - 2} 处请求表达式及 2 处 WebSocket 构造。包括缓存预取、资源请求和底层封装。下面列出 {len(multiple)} 处按操作或状态分流的调用，以及 {len(wrappers)} 处通用封装。每个表达式的原始行范围见 `source-ledger.jsonl` 的 `requests`。",
            "",
            "| 调用位置 | 分流结果或职责 |",
            "|---|---|",
        ]
    )
    for ref, labels in sorted(multiple.items()):
        parts.append(
            "| " + refs([ref], "frontend/") + " | " + " ".join(f"[{k}](#{k.lower()})" for k in labels) + " |"
        )
    for ref, _, reason in wrappers:
        parts.append(f"| `{ref}` | {esc(reason)} |")
    parts.extend(
        [
            "",
            '<a id="dispatch"></a>',
            "",
            "## 共用写入检查",
            "",
            f"下列 {len(ACTIONS)} 个 HTTP 操作由 `server/controls.py` 进入操作执行器。H053 先预留整个批次，再逐项派发。H107 根据表单切换设置或权限。具体写入和原生约束见各操作的条目。",
            "",
            "、".join(f"[{k}](#{k.lower()})" for k in ACTIONS),
            "",
        ]
    )
    for name, locations in common_refs().items():
        parts.extend([f"**{name}**　{SUMMARY[name]}", "", refs(locations, "backend/codex_rc/"), ""])
    parts.extend(
        [
            "## 各操作与消息的实现",
            "",
            "`api-index.jsonl` 中 `calls` 定位请求表达式，`browser` 也包括前置判断和响应处理。`symbols` 按实现区间列出相交的类或函数全名，含模块级声明的区间可能没有函数名。共享检查记录在 `sharedPython`。",
            "",
        ]
    )
    for row in api:
        key = row["id"]
        label = " · ".join(row["transport"])
        if key[0] in "ET":
            label += " · " + row["behavior"].split()[0]
        parts.extend(
            [
                f'<a id="{key.lower()}"></a>',
                "",
                f"### {key}　`{label}`",
                "",
                f"**{row['kind']}**　{esc(row['behavior'])}",
                "",
            ]
        )
        contract = row["contract"]
        if contract:
            line = "- 契约　" + refs(contract["spec"])
            if "operationId" in contract:
                line += f"　`{contract['operationId']}`　生成映射 " + refs(
                    [contract["method"], contract["operation"]], "frontend/"
                )
            parts.append(line)
        parts.append("- 浏览器　" + refs(row["browser"], "frontend/"))
        if row.get("calls"):
            parts.append("- 调用表达式　" + refs(row["calls"], "frontend/"))
        parts.append(
            "- 路由函数　"
            + "、".join(f"`{name}` " + refs([ref], "backend/codex_rc/") for ref, name in row["handlers"])
        )
        if row.get("commands"):
            parts.append(
                "- [共用写入检查](#dispatch)　"
                + refs([row["sharedPython"][0]], "backend/codex_rc/")
                + "　"
                + " ".join(f"`{c}`" for c in row["commands"])
            )
        parts.append("- Python 实现　" + refs(row["python"], "backend/codex_rc/"))
        names = list(dict.fromkeys(name for ref in row["python"] for name in row["symbols"][ref]))
        if names:
            parts.append("- 对应定义　" + " ".join(f"`{name}`" for name in names))
        if row["direct"]:
            parts.append("- 处理　" + compact(row["direct"]))
        if row["upstream"]:
            parts.append("- 上游　" + compact(row["upstream"]))
        if row["examples"]:
            parts.append("- 示例或独立适配器　" + compact(row["examples"]))
        observation = " ".join(f"`{s}`" for s in row["observed"])
        if not observation:
            observation = (
                "公共页面与文件另有 ASGI 检查" if key.startswith("P") else "本轮没有观察到浏览器请求"
            )
        if key[0] in "ET":
            observation = "通道级别　" + observation
        parts.append("- 观测　" + observation)
        tests = row["pythonTests"]
        parts.append(
            f"- Python 处理函数　{len(tests)} 个用例，"
            + f"[首个 {tests[0]}](checks.md#{tests[0].lower()})。"
            + compact(tests)
        )
        parts.append("")
    return text(parts)


def checks_page(proof):
    parts = [
        "# 测试编号与实际位置",
        "",
        "[总清单](README.md) · [验证边界](verification.md) · [测试核销数据](test-evidence.jsonl)",
        "",
        "V 对应固定前端或补充用例的引用区间。首个执行行来自 Node V8 覆盖记录。断言列只计入该区间内同步断言返回成功的次数，显示各套件合计。点击、等待、直接调用 assert(…)、异步断言、浏览器上下文以及辅助函数中的校验可能只有驱动记录。",
        "",
        "Y 对应 Python 夹具中实际运行的测试。cross 专项不跟踪路由，单独核对业务结果。其余测试的最后一栏标注用例期间进入过的路由函数，消息码为同一处理函数的映射集合。仅调用业务函数或验证其他组件时该栏为空。",
        "",
    ]
    rowlist = list(proof["checks"].values())
    for file, group in groupby(rowlist, key=lambda row: row["source"].split(":")[0]):
        parts.extend(
            [
                f"## `{file}`",
                "",
                "| 编号 | 源码行 | 首个执行行 | 同步断言 | 其他检查行 | 通过套件 |",
                "|---|---|---:|---:|---|---|",
            ]
        )
        for row in group:
            number = row["id"]
            label = row["source"].split(":")[1]
            first = min(hit for hit, _ in row["runs"].values())
            calls = sum(times for _, results in row["runs"].values() for _, times in results)
            names = " ".join(row["runs"])
            other = sorted({(ln, kind) for findings in row["observed"].values() for ln, kind in findings})
            details = "、".join(f"{ln} {kind}" for ln, kind in other) or "—"
            parts.append(
                f'| <a id="{number.lower()}"></a>{number} | {label} | {first} | {calls or "—"} | {details} | {names} |'
            )
        parts.append("")
    parts.extend(["## Python 隔离验证", "", "| 编号 | 源码 | 测试方法 | 相关处理函数 |", "|---|---|---|---|"])
    for number, row in proof["python"].items():
        parts.append(
            f'| <a id="{number.lower()}"></a>{number} | `{row["source"]}` | `{row["case"]}` | {compact(row["routes"])} |'
        )
    return text(parts)


def findings(entries):
    keys = {e["id"] for e in entries}
    out = []
    for line in lines(TOOLS / "findings.txt"):
        ids, detail = line.split(" ", 1)
        ids = ids.split(",")
        require(set(ids) <= keys, line)
        label = " ".join(f"[{k}](domains/{k[:3]}.md#{k.lower()})" for k in ids)
        out.append("| " + label + " | " + esc(detail) + " |")
    return out


def residuals_page(entries, blocks, scan, api):
    phases = Counter(f["file"]["kind"] for f in blocks.values())
    cuts = Counter()
    sizes = Counter()
    for item in blocks.values():
        kind = item["file"]["kind"]
        cuts[kind] += len(item["cuts"])
        sizes[kind] += item["file"]["bytes"]
    handled = [c for f in blocks.values() if f["file"]["kind"] in {"product", "style"} for c in f["cuts"]]
    direct = [c for c in handled if c.get("refs")]
    indirect = [c for c in handled if not c.get("refs")]
    support = [
        g
        for f in blocks.values()
        if f["file"]["kind"] in {"product", "style"}
        for g in f["groups"].values()
        if not g["refs"]
    ]
    parts = [
        "# 排除结果、可达性和主线差异",
        "",
        "[总表](README.md) · [文件索引](sources.md) · [逐段记录](source-ledger.jsonl) · [验证范围](verification.md)",
        "",
        "## 副本核销",
        "",
        f"固定提交 `{BASE}`。初次逐段核销使用 `remaining/frontend/`。运行 `replay` 复查时另建 `replay.*/frontend/`，保留原始快照、运行副本和初始排除区。输出 `area` 对应本次重放目录，其中 `removed.jsonl` 是实际移除日志，`remaining` 是文件剩余数。",
        "",
        "| 类别 | 文件 | 移除区间 | 原始字节 |",
        "|---|---:|---:|---:|",
    ]
    for kind, name in CATEGORIES.items():
        parts.append(f"| {name} | {phases[kind]} | {cuts[kind]} | {sizes[kind]} |")
    parts.extend(
        [
            f"| 合计 | {sum(phases.values())} | {sum(cuts.values())} | {sum(sizes.values())} |",
            "",
            "逐文件按原始坐标验证首尾相接、分组范围、Git blob、整文件与区间的 SHA-256。重放先比对完整副本，再按引用顺序移除已登记区间，最后处理支持代码。每一段均读取实际字节并核对后才移除，空文件才可移出。段数随源码引用细化而变化。",
            "",
            f"运行代码和公共样式中，{len(direct):,} 个区间（{sum(c['bytes'] for c in direct):,} 字节）有直接入口编号，{len(indirect):,} 个区间（{sum(c['bytes'] for c in indirect):,} 字节）随所属职责段核销。零残留表示全部原始字节已归类并从重放副本中移除。功能语义由分域清单、实现与测试共同说明。",
            "",
            f"职责分段中有 {len(support)} 段运行代码或公共样式没有单独的入口行，内容包括导入、导出、类型、属性声明、纯展示样式等。其用途和关联域在 group 中逐一列明。区间未带 refs 表示通过所属 group 核销。",
            "",
            "### 逐段记录的读法",
            "",
            "- `file` 给出原始路径、Git 对象、长度、摘要、类别、依赖与反向引用。`uses` 和 `usedBy` 同时收录类型依赖与运行依赖，另补引导脚本、页面和工作线程按路径引用的文件。",
            "- `sites` 的六列依次是开始行、结束行、入口类型、元素与摘要、动作、编号。`entry` 为原生或事件节点，`relay` 为组件传递，`state` 为语义和状态展示。同一物理节点可以有多个功能编号。",
            "- `bindings` 分别给出指令起止、类别、编号与指令文本。`automatic`、`guards`、`support` 分别标记监听和消息、条件和循环、回调和样式断点等。语法节点表依据明确的源码行交集整理，不能据此证明某一分支在运行中触发过。",
            "- `requests` 的四列为开始行、结束行、请求对应的全部操作编号、共享适配器说明。共享封装没有单独的业务编号。动态分流表达式可以对应多个操作。",
            f"- `platform` 记录 {scan['counts']['browser-operation']} 个浏览器 API 访问或控件操作的语法位置，包括焦点、视口、剪贴板、浏览历史、存储和工作线程。按开始行核对实际引用，记录首尾行、类别、对应入口及表达式摘要。这些位置可与监听器和事件指令重叠。",
            "- `contracts` 按路径、方法、数据模型与操作标记生成类型。`declarations` 给出测试声明起止、直接关联编号及补充说明。参数化的一处声明可运行多次，脚本式断言也可没有 test 声明。没有直接关联时必有辅助函数去向或夹具与构建用途。",
            "- `group` 给出所属功能域、用途、直接引用范围的编号并集。`remove` 是原始字节的独占区间，`group` 值为该文件中职责段的首行。前端测试文件中的 refs 表示验证关联，和运行实现的引用分开理解。",
            "",
            "### 通过公共职责核销的实现与样式",
            "",
            "本表列出整段都没有直接入口编号的源码分组。路径相对 `frontend/src/`，行号取自原始快照。核销理由对应 `group.supportReason`。",
            "",
            "| 文件与行号 | 功能域 | 归类理由 |",
            "|---|---|---|",
            *[
                f"| `{g['file'].removeprefix('frontend/src/')}:{g['start']}-{g['end']}` | {'、'.join(g['domains'])} | {esc(g['supportReason'])} |"
                for g in support
            ],
            "",
            "### 主入口与独立文件",
            "",
            "从 Vite 配置、注入的文档入口、静态和动态导入及工作线程引用出发，构建依赖图中未直接引用的源码或公共文件只有三份。`public/icons/icon.svg` 由 `server/web.py:674-679` 白名单直接提供，另有两个 PNG 用于安装。`public/assets/pele-license.txt` 与 `public/assets/xterm-license.txt` 是静态分发的许可文本。三者均通过隔离 ASGI 读取。",
            "",
            f"生成类型覆盖 {scan['counts']['path']} 个路径、{scan['counts']['operation']} 个操作及 {scan['counts']['schema']} 个模型。构建依赖、测试夹具、取色对照页、安装锁与测试脚本不作为可见产品入口。所有可见操作的对应行和所有非产品文件的用途可独立查询。",
            "",
            "## 特殊范围",
            "",
            "下表单列依赖非默认响应、历史数据或额外组件入参的行为，及容易误读为可执行操作的展示。主线页面不可触发的保留分支也留有编号，便于核销。依赖图说明模块关系，不能证明任意配置下的动态可达性。",
            "",
            "| 编号 | 范围 | 解释 |",
            "|---|---|---|",
        ]
    )
    for raw in lines(TOOLS / "boundaries.txt"):
        domain, spec, kind, value = raw.split(" ", 3)
        selected = []
        for group in spec.split(","):
            a, _, b = group.partition("-")
            selected.extend(f"{domain}-{i:03}" for i in range(int(a), int(b or a) + 1))
        parts.append(
            f"| [{compact(selected)}](domains/{domain}.md#{selected[0].lower()}) | {kind} | {esc(value)} |"
        )
    declarations = [row for file in blocks.values() for row in file["file"].get("declarations", [])]
    notes = lines(TOOLS / "test-notes.txt")
    pieces = sum(bool(r[2]) for r in declarations)
    parts += [
        "",
        "### 测试反查",
        "",
        f"主线有 {len(declarations)} 处 test 声明，其中 {pieces} 处在声明范围内关联到清单的测试位置。下表记录转调辅助函数的声明、测试夹具自检和构建验证。参数化用例与运行次数单独计数。",
        "",
        "| 声明位置 | 归属及说明 |",
        "|---|---|",
    ]
    for raw in notes:
        ref, reason = raw.split(" ", 1)
        parts.append(f"| {refs([ref], 'frontend/')} | {esc(reason)} |")
    parts += ["", "### 没有页面直接调用的 HTTP 操作", "", "| 编号 | 接口 | 说明 |", "|---|---|---|"]
    for row in api:
        if row["kind"] != "已接入":
            key = row["id"]
            parts.append(
                f"| [{key}](api-mapping.md#{key.lower()}) | `{row['transport'][0]}` | {row['kind']}。{esc(row['behavior'])} |"
            )
    parts += [
        "",
        "## 迁移时应单独核对的现状",
        "",
        "这些是固定快照中观察到的表现或实现限制，迁移时是否沿用需单独判断。",
        "",
        "| 对应记录 | 主线表现 |",
        "|---|---|",
        *findings(entries),
    ]
    return text(parts)


def scenarios(entries):
    table = {e["id"]: e for e in entries}
    selected = set()
    result = []
    cases = set()
    for row in lines(TOOLS / "scenarios.txt"):
        area, name, goal, tags = row.split("|")
        require(name not in cases and area and goal and tags, row)
        cases.add(name)
        keys = tags.split()
        require(len(keys) == len(set(keys)), row)
        links = []
        for key in keys:
            selected.add(key[:3])
            require(key in table, key)
            test = table[key]["verification"]
            require(test["tests"] and test["status"] in ("断言通过", "驱动通过"), key)
            links.append(f"[{key}](domains/{key[:3]}.md#{key.lower()})")
        result.append(f"| {area} | {name} | {goal} | {' '.join(links)} |")
    require(selected == DOMAINS.keys(), "Missing runtime domain")
    return result


def verification_page(entries, proof, api, measured):
    meta = proof["run"]
    decision = Counter(e["verification"]["status"] for e in entries)
    javascript = proof["checks"]
    direct = sum(asserted(v) for v in javascript.values())
    driver_kinds = Counter(
        kind
        for e in entries
        if e["verification"]["status"] == "驱动通过"
        for kind in e["verification"]["driver"]
    )
    runtime = sum(row["id"].startswith("H") and bool(row["observed"]) for row in api)
    handlers = {tuple(h) for row in api for h in row["handlers"]}
    parts = [
        "# 验证记录与复现",
        "",
        "[总表](README.md) · [逐项证据](checks.md) · [原始坐标核销记录](source-ledger.jsonl) · [行为差异](residuals.md)",
        "",
        f"提交 `{BASE}`。证据汇总于 {meta['date']} UTC，汇总环境为 Node.js `{meta['node']}`，Playwright `{meta['playwright']}`，`{meta['python']}`。使用固定快照的前端构建和隔离 Python 服务。",
        "",
        "## 实际运行结果",
        "",
        "| 套件 | 范围 | 结果 |",
        "|---|---|---:|",
    ]
    for name, (_, label) in SUITES.items():
        ok = proof["suites"][name]["ok"]
        result = f"{ok}/{ok}" if ok else "通过"
        skipped = proof["suites"][name].get("skipped", [])
        if skipped:
            result = f"{ok}/{ok + len(skipped)}，{len(skipped)} 项仅 Chromium 支持"
        parts.append(f"| `{name}` | {label} | {result} |")
    parts.extend(
        [
            "",
            "“通过”表示以进程退出码和完整结束标记验收的脚本。WebKit 和 Firefox 各跳过同一项依赖 Chromium DevTools 协议的触控检查，脚本逐条校验跳过原因。分域、整旅程、跨内核子集与性能夹具存在重叠，不将它们累加成互不重复的用例数。浏览器检查只连接回环夹具或本地拦截的导航，上传、永久删除、审批、SSH、终端输入与更新都使用合成对象。",
            "",
            "前一基线 `d2af81d9` 的一次隔离补测通过 1,196/1,197。通知面板用例把打开面板后的迟到读取算入按钮请求。延迟响应可复现，多出的请求为读取，未发现重复提交。补测现先确认首读结束和按钮可用，再逐步核对按钮请求及失败回读。表中数据仅取当前固定版本，未沿用上次结果。",
            "",
            "本次首轮补测中，工作台插入新函数后，旧测试按行号提取的回调漏掉卸载清理，两个副本都在同步脚本的初始化断言失败。已改为由 Vue 和 TypeScript 按名称定位声明，保留清理断言，另核对选中的原始源码。首轮未通过的结果未计入验收。",
            "",
            "交接时的普通副本保留了完整日志与覆盖数据。转移到本工作树后，仅重定位 V8 数据中两处测试目录的文件地址。以固定版本源码重新计算的命中行、断言、请求与套件结果和原汇总完全一致。另核验 Python 用例、输入摘要及各组结束标记。",
            "",
            "交接的独立控件副本在手机拖动置顶会话后等待三行列表超时（`frontend/tests/workspace/session-selection.mjs:191`），该组通过 375/376。新副本遇到同一超时。隔离复现时，前两行已正确交换，但先前从头像滑动引起的惯性滚动触发了历史分页，列表出现第四行。两份观察均排除。",
            "",
            "仅在独立控件观察的工作台套件中，模拟手指从会话头像滑动后停留 150 毫秒再抬起。四次专项复核均通过。保留滚动、侧栏、拖动、写入、三行顺序与重载断言，没有拦截分页请求。一次中途停止的观察未计入结果。正式控件观察使用全新副本一次采集四组。普通套件使用原始手势。",
            "",
            "## 按情境核对运行路径",
            "",
            "各行列出同类条件下需要对照的行为。入口编号可跳转到对应实现和 V、Y 测试位置。一个情境可由多个独立用例构成，不要求所有动作在一次运行中连续发生。完整入口见分域清单。",
            "",
            "| 分组 | 情境 | 核对重点 | 入口 |",
            "|---|---|---|---|",
            *scenarios(entries),
            "",
            "## 证据能证明什么",
            "",
            f"- 共 {len(entries):,} 条记录引用 {len(javascript):,} 处前端测试位置，其中 {direct:,} 处记录到区间内同步断言成功。{decision['断言通过']:,} 条至少有一处这类断言，{decision['驱动通过']:,} 条只在引用位置记录到执行过的测试驱动行。两类都要求所属套件成功，后者包括 Playwright 等待、直接调用 `assert(…)`、异步检查、事件触发和在其他位置统一断言的参数化用例。仅对 `assert.equal`、`assert.ok` 等明确记录的同步方法计次。",
            f"- 仅有驱动证据的条目中，{driver_kinds['条件等待行']} 条执行条件等待，{driver_kinds['直接断言行']} 条执行直接调用 `assert(…)` 的行，{driver_kinds['异步断言行']} 条含异步断言。这些分类可重叠。记录此类证据要求找到至少一个对应的实际执行行，单有点击或定时等待不能满足条件。",
            "- 双页联调使用固定提交的 `scripts/probe-browser-receipts.py` 与 `frontend/tests/browser-receipts.mjs`。两个页面验证常用和全部操作的并发编辑、同号会话跨设备移动与重载、空闲目标替换时保留另一页的草稿、Plan 变更和发送竞争等。手机布局的跨设备拖动用 Playwright dragTo，长按另见触摸夹具。脚本中 Python 的 6 个联调用例按套件计数，浏览器断言有独立 V 号，不另计为 Y 号。",
            "- `test-evidence.jsonl` 按 run、suite、check 和 python 分行。V 号 runs 中每个套件的第一项是区间内最早的 V8 命中行，第二项列出同步断言的实际行号及成功次数。`executed` 保留对应区间所有命中的驱动行，`observed` 单列等待或直接、异步断言的驱动行。相同断言可能在多种布局、多个参数、多个套件中重复执行。公共焦点、终端字节、表单校验等辅助函数的断言需与入口自身调用行合看。",
            f"- 独立补充集包含 {proof['supplements']['declarations']:,} 个测试声明和 {proof['supplements']['markers']:,} 处 `// CHECK` 标记。脚本核对每个声明都含入口引用的实测行，逐个标记检查其下一行是否被引用且在补充套件实际执行。参数化声明可运行多次，标记也可共用。",
            "- Node V8 跟踪的是驱动程序的行。即使执行了断言，也只证明断言所检查的值。不会据此给所有组件分支、真机状态或生产服务标记通过。",
            "- 例如 [W09-226](domains/W09.md#w09-226) 至 [W09-238](domains/W09.md#w09-238) 的异常回执由 `tests/refresh-order.test.mjs:55-67` 在页面内构造。测试位置引用 Node 调用、提示判断和逐项结果断言，不把浏览器内的回调行记作 Node 命中。[W23-206](domains/W23.md#w23-206) 同时列出按下后的焦点检查调用和 `harness.mjs` 的共享断言。",
            f"- 浏览器请求观察覆盖 {runtime} 个不同 HTTP 操作，包含显式调用的单条归档适配器 H083。仅按 HTTP 方法与契约路径归并，不记录参数、请求正文或身份信息。测试里的成功与失败响应都可产生请求命中。",
            f"- {len(proof['python'])} 个 Python 测试中，路由跟踪集合进入了全部 {len(handlers)} 个不同的路由处理函数。工作区与页面等 {sum(proof['suites'][i]['ok'] for i in ('fixtures', 'routes'))} 个用例采用 sys.monitoring 的 PY_START，按测试时间段、定义文件、首行和函数名比对。Y 号的 `handlers` 保存实际命中的文件、定义起始行和函数名，逐函数核对后才归并接口编号。处理函数被调用不能证明其中每个分支均已执行，异步任务也可能在同一测试期间运行。",
            f"- {sum(bool(e['verification']['python']) for e in entries)} 条记录另选了与业务行为直接相关的 Python 测试位置，涉及 {len({p for e in entries for p in e['verification']['python']})} 个不同的 Y 号。其余服务端依据按接口和处理函数反查。前端点击、服务端判断和原生操作可用不同用例验证。",
            "- 各接口在独立的浏览器夹具和 Python 夹具内核对。双客户端、共享登录、终端回显及回执另由指定联调脚本运行，不能把两份独立夹具证据拼成每项均完成真实端到端联调。",
            "- `test-evidence.jsonl` 保存基线、归并脚本摘要和各套件用例输入摘要。`check` 在本地核对已记录证据及测试代码版本。普通复核用 `test` 和 `compare`。不同套件使用该目录各自最近一轮记录，摘要覆盖脚本和用例，不覆盖安装环境及每次构建产物。完整复现或更换依赖、浏览器、Node.js 后应从新目录开始。",
            "",
            "## 从固定提交复现",
            "",
            "从 Linux 仓库根目录运行，使用 Bash、realpath 和不含空格或 # 的仓库路径。需有主线 `427337c0` 到 `6b5d8622` 的完整历史及旧清单提交 `3d136291`（浅克隆可能缺失），还需 Node.js 22.23、npm、Python 3.13、venv、项目的构建环境及 Playwright 对应的 Chromium、Firefox 和 WebKit。快照不使用当前工作树的产品文件。",
            "",
            "```bash",
            "set -eu",
            "tool=docs/web-feature-inventory/tools/inventory.py",
            'lab=$(python3 -B "$tool" snapshot)',
            'python3 -B "$tool" setup "$lab"',
            'python3 -B "$tool" check "$lab"',
            'python3 -B docs/web-feature-inventory/tests/test_inventory.py "$lab"',
            'node docs/web-feature-inventory/tools/check-reader.mjs "$lab" chromium webkit firefox',
            'python3 -B "$tool" replay "$lab"',
            "```",
            "",
            '`setup` 在副本安装 npm 锁定依赖、解析源码、构建并创建独立 Python 虚拟环境。npm 缓存完整时可加 `--npm-offline`。如缺浏览器，使用副本中的 `"$lab/run/frontend/node_modules/.bin/playwright" install chromium firefox webkit`。现有验证目录可跳过 setup。仅重新提取语法索引用 `scan`。`check` 核对当前文档。每次 `replay` 创建独立排除副本，日志位于输出 `area` 指定的重放目录中的 `removed.jsonl`。',
            "",
            "仅核对静态归属、增量及移除过程时，可运行 `python3 -B docs/web-feature-inventory/tools/checkpoint.py \"$lab\" --replay`。有待审草稿时优先读取 `pending.jsonl`，否则读取 `entries.jsonl`。输出会注明输入文件。静态核对不采纳或生成运行结论。",
            "",
            "重新执行全部验证后，先复核本次证据，再按需更新交付文件。",
            "",
            "```bash",
            'python3 -B "$tool" test "$lab"',
            'python3 -B "$tool" compare "$lab"',
            "```",
            "",
            "工具自检使用内存构造的错误登记和临时副本，核对缺项、重复编号、测试证据缺失、查询与重放保护。`check-reader.mjs` 另在禁用网络的浏览器中检查离线阅读版，验证编号、筛选、接口与测试展开、窄屏和返回操作。Chromium 还逐页打开每一条详情。自检数量不计入产品用例。",
            "",
            "`compare` 还检查复跑是否再次执行原文档列出的同步断言、直接或异步断言及等待行，允许重复次数变化。可在 test 后加 `unit workspace browser operations accessibility auth python fixtures routes cross webkit firefox history performance extra paths review` 的子集。`paths` 为复核阶段追加的时序、布局和异常变体，可独立运行，位于 `tests/paths/`。`review` 逐项验证从证据反查发现的条件分支，位于 `tests/review/`。仅检查一个补充文件时用 `case-links` 等套件名。单个文件的通过记录不能代替完整 extra。",
            "",
            "`capture` 将完整通过的本轮证据与清单重新写入文档目录，`render` 沿用现有证据重新生成阅读版和核销明细。二者会更新文档，普通复核只用 `check`、`replay` 和 `compare`。若更改入口本身，先编辑 `entries.jsonl` 的正文与引用，再重新验证。各次调用次数及日期可能变化。",
            "",
            "### 独立控件观察",
            "",
            f"另在一份全新副本的 Vue 模板上添加内存标记，运行 Chromium 分域、完整旅程、操作和 `extra` 补充集。共观察 {measured['sites']} 处原生控件或事件节点，其中 {measured['sites'] - measured['disabled']} 处记录到点击、提交、选取、触摸或对应事件，另有 {measured['disabled']} 处禁用选项只核对挂载和不可选。静态首屏的重载链接在原始 HTML 中单独验证。",
            "",
            f"原生节点上的 {measured['native']} 条 Vue 绑定按 DOM 事件展开，共 {measured['phases']} 对绑定与事件。逐个比对键盘按键修饰符、复选和单选框的 change、触摸四阶段及遮罩的按下、抬起、取消与点击。其他 {measured['relay']} 条是组件传参或转发，结合 `bindings` 和对应测试核对。动态列表按模板位置汇总，不按运行时生成的元素个数计数。",
            "",
            "四处只读选项分别对应 [系统待选](domains/W05.md#w05-057)、[辅助问题](domains/W03.md#w03-026)及[其设置入口](domains/W03.md#w03-111)、[当前模型](domains/W20.md#w20-144)和[当前推理强度](domains/W20.md#w20-154)。对应测试对原控件另有禁用断言。",
            "",
            "[控件观察数据](control-evidence.jsonl)保存模板位置、所需事件、命中套件及独立构建标记摘要。`bindings` 依次为指令首尾行、指令名与要求的事件，`primary` 列出至少应命中一项的事件。只读文本域可通过聚焦、单击或复制核对。捕获到事件表明它经过该元素，不能证明所有修饰条件、回调、组件转发或业务结果。正式回归另用未加标记的版本。",
            "",
            "复查时使用独立目录。构建标记记录 `probe.mjs` 的摘要，启动观察和汇总时逐次核对。整套观察每个套件运行一次，防止混入历史记录。",
            "",
            "```bash",
            'probe=$(python3 -B "$tool" snapshot)',
            'python3 -B "$tool" setup "$probe"',
            'python3 -B "$tool" observe "$probe"',
            'python3 -B "$tool" compare-observations "$probe"',
            "```",
            "",
            "`compare-observations` 校验控件、事件和来源，不要求重跑时命中该事件的所有套件都相同。仅在需要替换记录时使用 `capture-observations`。两者都拒绝失败、重复或不完整的观察运行。",
            "",
            "## 验证限制",
            "",
            "- 手机竖屏、横屏、长按、滑动、键盘与输入法使用合成视口、触点或浏览器事件。Firefox、WebKit 仅跑表中专项。未做物理 iPhone、Android、系统键盘、系统剪贴板及完整读屏器人工验收。",
            "- 手机菜单编辑器的触摸拖动与轻点取消分别验证。预检时曾在合成拖动结束后立即轻点取消，收到触点和指针事件但未合成点击。连续手势在实体设备上的表现尚待确认。",
            "- PWA 安装、操作系统通知授权和推送、Bark、外部教程链接与公共代码托管服务使用模拟响应、模拟工作线程或本地导航拦截。未真实推送、提交问题或检查外站可用性。",
            "- 隔离 SSH 和 App Server 使用测试身份与协议夹具。真实目标、跨公网代理、共享后台、原生权限策略、长期网络中断、生产升级和永久删除未实操。浏览器记录不能作为线上授权证明。",
            "- 性能夹具验证本次样本与预算，不代表长期运行数据。第三方协议版本变化、动态后端选项和未来分支变化需另行核对。",
        ]
    )
    return text(parts)


def home(entries, blocks, scan, proof, api, upstream):
    counts = scan["counts"]
    captions = Counter(v["kind"] for v in api if v["id"].startswith("H"))
    groups = defaultdict(list)
    for e in entries:
        groups[e["id"][:3]].append(e)
    special = sum(bool(e["boundary"]) for e in entries)
    sections = sum(len(f["groups"]) for f in blocks.values())
    cuts = sum(len(f["cuts"]) for f in blocks.values())
    parts = [
        "# Codex RC 主线 Web 功能清单",
        "",
        f"`feature/rust-rc-frontend` 已同步主线 `{upstream[:8]}`。最后一笔仅更新部署交接记录，产品核销与测试基准为 `{BASE}`。覆盖 Web 界面、交互、自动行为及对应的 Python 实现。纯后端功能与 Rust 差距不在这份清单内。",
        "",
        f"**{len(groups)} 个功能域，{len(entries):,} 条记录，{len(blocks)} 份前端文件。** 同一个动作通过不同菜单、快捷键、手机手势等入口触发时分别登记。主动操作、自动行为、状态、失败分支和保留能力都占用编号，不能把总数理解为不同按钮的数量。特殊范围有 {special} 条，详见[可达性和行为差异](residuals.md)。",
        "",
        "## 从哪里查",
        "",
        "- 从旧版迁移时先看[主线逐提交分析与编号变化](changes.md)，可按编号反查[增量数据](changes.jsonl)。",
        "- 检查菜单时可用[会话菜单入口对照](menu.md)，按全部区、常用区、桌面点击、回车、空格和手机轻点定位。",
        "- 需要搜索和筛选时可生成[单文件离线阅读版](#离线阅读版)，同时查看行为、模板绑定、接口与验证证据。",
        "- 按界面逐项复核，点击下表的功能域，或从[运行情境](verification.md#按情境核对运行路径)进入。记录包含触发条件、正常结果、异常表现、权限和上游数据、源码位置、接口与测试编号。",
        "- 按接口反查，打开[前端到 Python 的对照](api-mapping.md)。用 H、E、T 或 P 编号查看适配器、路由、业务函数、原生方法或持久化处理。",
        "- 按源码核销，使用[文件索引](sources.md)及[逐段移除记录](source-ledger.jsonl)。短名后是固定快照的原始行号。",
        "- 按验收证据查阅[测试编号](checks.md)及[验证结果与复现命令](verification.md)。限制和异常保留在清单里，不代表变更建议。",
        "",
        "## 逐域入口",
        "",
        "每行按是否处理服务请求或消息分为三列。处理含响应回调、失败处理与条件调用。仅上游表示只借用已有数据或依赖接口状态。其余含浏览器本地行为、外链及纯示例。三列相加等于记录数。",
        "",
        "| 功能域 | 记录 | 处理 | 仅上游 | 其余 | 范围 |",
        "|---|---:|---:|---:|---:|---|",
    ]

    def totals(rows):
        return " | ".join(f"{n:,}" for n in area(rows))

    for d, label in DOMAINS.items():
        parts.append(f"| [{d} {label}](domains/{d}.md) | {totals(groups[d])} | {OVERVIEW[d]} |")
    parts.extend(
        [
            f"| **合计** | {totals(entries)} | |",
            "",
            "## 核对结果",
            "",
            f"- 源码覆盖 {sections:,} 个职责分段、{cuts:,} 个移除区间。按固定 Git 对象验证，排除重放副本中剩余文件为 0。复查以 `replay` 输出的 `area` 和 `remaining` 为准，完整快照与运行副本不参加移除。",
            f"- 模板共 {sum(len(f['file']['sites']) for f in blocks.values())} 处原生、转发与状态节点，含 {counts['tag.button']} 个按钮、{counts['v-on']} 条事件指令和 {counts['v-model']} 条双向绑定。动态菜单、富文本生成控件、键盘、触摸和自动监听另依实际行为拆分。",
            f"- 接口共 {sum(captions.values())} 个 HTTP 操作，其中 Web 已接入 {captions['已接入']} 个，独立适配器 {captions['保留适配器']} 个，教程示例 {captions['教程文本']} 个，页面无调用 {captions['无页面调用']} 个。另核对两个 WebSocket 通道及其消息，页面与资源也有专门记录。",
            f"- 前端三个补充套件共通过 {sum(proof['suites'][k]['ok'] for k in ('extra', 'paths', 'review')):,} 例。Python 的 `routes` 和 `cross` 共通过 {proof['suites']['routes']['ok'] + proof['suites']['cross']['ok']} 例，其中 6 例复用主线用例。各套件使用合成环境，生产服务和物理设备仍有[验证限制](verification.md#验证限制)。",
            "",
            "## 离线阅读版",
            "",
            "在仓库根目录执行 `python3 -B docs/web-feature-inventory/tools/browse.py`，用浏览器打开命令输出的 HTML 文件。只用 Python 标准库，默认在 `.local/` 中新建文件。也可指定 `--output 清单.html`，已有文件不会被覆盖。生成后无需联网或启动 Codex RC。",
            "",
            "可按功能域、接口关系、验证范围及相对上版的变化筛选。内容有修订时可在详情展开旧字段。完整编号按关联关系精确匹配，空格分隔的关键词必须同时满足。试用 `W17-025` 查回车发送、`H053` 查批量操作、`AccountProfile @keydown.esc.stop` 查资料页 Esc 绑定。输入 `改动=SessionMenuEditor.vue` 或 `改动=session_order.py` 反查变更。展开详情中的改动行、接口和测试编号可查看两版行号、具体函数及命中位置。详情标题上方的编号是页内链接，打开文件时也可在地址末尾加 `#W17-025`。",
            "",
            "接口关系默认按整条记录分类。输入完整接口编号后，关系筛选只看指定的接口。用 `H114` 加“直接处理”查排序写入，用“仅上游”查看依赖排序结果的其他操作。若同一接口兼具两种关系，列入直接处理。输入多个接口编号时，每个都必须满足条件。改动文件可能涉及共用事件，用 `改动=session_order.py H114` 可限定到排序接口。",
            "",
            "离线阅读版以 Web 入口为主。无关联入口的服务操作请看[接口对照](api-mapping.md)，要按源码行范围或未直接关联入口的测试反查，请使用下列命令。",
            "",
            "## 数据查询",
            "",
            "`entries.jsonl` 是逐入口的中文主表。`transport` 为直接处理的接口编号，`requires` 为已有数据与进入条件，`examples` 标记教程和适配器。用编号关联 `api-index.jsonl` 可获取完整 Python 文件、函数与原生或存储行为。`checks` 是测试源位置，`verification.tests` 对应 `test-evidence.jsonl` 中的 V 号。",
            "",
            "以下命令在仓库根目录执行，不需要联网、安装应用或启用真实服务。`--source` 默认按短名查产品文件，测试文件可传完整路径。若只命中共享区间，可扩大到原始行号范围，或用 `--binding` 查多行事件指令的精确归属。",
            "",
            "`--changed-file` 用[两版改动行](changed-files.jsonl)反查直接相交的记录，包含旧版已删除片段。Python 文件先找相交接口，再按接口关系找当前入口。`--json` 的 `changedFiles` 列出新旧两侧编号。命中改动行并不表示入口本身发生变化，可叠加 `--change` 限定清单内容的变化。",
            "",
            "```bash",
            "q=docs/web-feature-inventory/tools/query.py",
            'python3 -B "$q" W17-025',
            'python3 -B "$q" --api H053',
            'python3 -B "$q" --change new --api H114',
            'python3 -B "$q" --api H114 --upstream',
            'python3 -B "$q" --api H037 --example',
            'python3 -B "$q" --change revised --domain W19',
            'python3 -B "$q" --changed-file SessionMenuEditor.vue --change new',
            'python3 -B "$q" --changed-file session_order.py --api H114 --direct',
            'python3 -B "$q" --source SessionWorkspace:2514 --binding @click',
            'python3 -B "$q" --source AccountProfile:35 --binding @keydown.esc.stop',
            'python3 -B "$q" --python server/controls.py:618 --domain W17',
            'python3 -B "$q" --search 停止 --domain W17',
            'python3 -B "$q" --test V0001',
            "```",
            "",
            "[清单数据](entries.jsonl) · [接口数据](api-index.jsonl) · [验证数据](test-evidence.jsonl) · [控件观察](control-evidence.jsonl) · [工具](tools/) · [补充测试](tests/)",
        ]
    )
    return text(parts)
