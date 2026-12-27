"""Generate human-readable review documents from the same validated inventory."""

from catalog import DOMAINS, STATUS
from common import BASE
from ledger import EVIDENCE_LABEL
from report_data import GAPS, GRADE_HINT, STATUS_HINT


def md_table(headers, rows):
    def line(values):
        return "| " + " | ".join(str(s).replace("|", r"\|").replace("\n", " ") for s in values) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def note(r):
    return f"对照主线 `{BASE['main'][:8]}` 和 Rust `{BASE['rust'][:8]}`。验证记录日期为 {r.proof.results['day']}。由 [生成工具](../../scripts/feature-inventory/build.py) 输出，维护入口见 [编写约定](AUTHORING.md)。"


def feature(code):
    domain = code[:3]
    return f"[{code}](domains/{domain}.psv)"


def overview(r):
    s = r.stats
    u = s["upgrade"]
    ref = "updates/" + r.upgrade.key
    changes = u["categories"]
    effects = md_table(["对照项目", "条目数"], [*changes.items(), ("原条目及评审未改", u["unchanged"])])
    distribution = md_table(
        ["Rust 判定", "条数", "含义"], ([k, s["status"][k], v] for k, v in STATUS_HINT.items())
    )
    grades = md_table(
        ["证据级别", "综合", "主线及共享前端", "Rust 专项", "读法"],
        (
            [k, *[s["test"][side][k] for side in ("all", "main", "rust")], hint]
            for k, hint in GRADE_HINT.items()
        ),
    )
    return f"""# Codex RC 主线功能与 Rust 对照

{note(r)}

[打开离线清单](index.html) · [Excel 功能表](features.csv) · [Rust 差距和顺序](gaps.md) · [代码核销](coverage.md) · [交叉核查与验证](crosscheck.md)

**{s["features"]:,} 项独立验收行为，{len(DOMAINS)} 个领域，{s["gaps"]:,} 项仍有实现差距。** 首期核心操作的支持情况、涉及的编号和下一步验收集中在 [差距报告](gaps.md)。条目大小不同，不按数量估算工时或完成百分比。

**哪些实现值得保留或改进？** [逐项方案对照](comparison/README.md)结合 Codex Gateway、官方 Codex 等 {len(r.comparison.projects)} 个项目，按相同编号列出取舍、推荐方案、源码与验证办法。先读 {len(r.comparison.focus)} 个跨功能问题，或直接下载[逐项建议表](comparison/recommendations.csv)和[证据反查表](comparison/evidence.csv)。建议与实现状态分开记录。

## 本次主线更新

主线从 `{u["previousMain"][:8]}` 快进到 `{r.upgrade.key}`。后端分支分三次合入这 {u["commits"]} 个主线提交。最后一次合并 `{s["rust"][:8]}` 的第一父提交是已同步前十次提交的后端 `{u["previousInventory"][:8]}`，第二父提交是主线 `{r.upgrade.key}`。主线没有引入 Rust 代码。[上轮记录](updates/7fa96714.md)保留当时的验证范围。

[逐提交说明]({ref}.md) · [提交表]({ref}-commits.csv) · [{len(r.upgrade.changes)} 个变更文件]({ref}-files.csv) · [{len(r.upgrade.delta)} 项功能及依据变化]({ref}-features.csv) · [编号复核]({ref}/numbering.psv)

**原版工作台的两处写入问题。** 单目标和多目标排序统一调用 `PATCH /api/v2/session-order`。Rust 缺少该路由，实际返回 405，拖动和键盘换位这 {changes["Rust 判定变化"]} 项从「部分实现」调整为「未实现」。原版冒烟在此中止。上轮发现的整包外观保存 422 仍可复现。见 [运行证据与限制](crosscheck.md) 和 [Rust 差距](gaps.md)。

{effects}

每个编号只计一次。使用上表顺序，优先标记 Rust 判定改变。仅行号变化要求前后引用的路径和对应行文本都相同。原条目未改仅说明该条结构化记录与评审未改，不能由此推断底层实现没有任何变动。

## 使用入口

- [本轮新增](index.html#features?delta=新增)可与功能域、Rust 状态、验证或评审筛选组合使用。进入[代码核销](index.html#files?tab=commits)查看每次主线提交、文件变化及功能变化，点击编号可跳回完整条目。

- 下载单个 `index.html`，在浏览器本地打开即可搜索，页面自带数据。GitHub 源文件预览不运行脚本。输入 `/` 聚焦搜索，也可在地址尾部加 `#F12-003` 定位一条。单独输入完整编号可精确定位，多词按同时命中筛选。展开查看操作条件、原生协议、实现位置、失败分支、测试和验收。
- 在「[方案对照](index.html#review)」中组合筛选领域、Rust 状态、建议、参考项目、对照关系及重点问题。比如打开 `#review?project=gateway&action=调整` 查看引用 Gateway 的调整项。检索和导出均可离线完成，点击外部源码链接才访问 GitHub。
- 想找 Rust 尚未支持的交互，打开「迁移差距」，选择依赖阶段及领域。想找没有直接 Rust 证据的行为，在「功能清单」的测试来源选「Rust 专项」，再选「无直接测试」。可导出**筛选后的全部行**，包含其他分页。
- [功能表](features.csv) 按编号排列，[差距表](gaps.csv) 按建议实施次序排列。功能表的“测试依据”包含直接引用和反查位置，[测试关联表](evidence.csv) 另列来源方式、执行批次与证据限制。表格使用 UTF-8 BOM，可直接用 Excel 打开。以文本导入可保留长编号和路径。
- 当前主线与 Rust 提交中的 `backend/`、`frontend/`、`tests/`、HTTP 和事件契约相同。盘点只使用独立 Git 快照及隔离验证，不改产品代码，不接管旧库，不执行生产发布。

## 如何读实现状态

{distribution}

举例，{feature("F12-001")} 的普通文本与 {feature("F12-002")} 的指定轮次追加有实现，{feature("F12-003")} 的连续发送在相同消息路径上被拒绝。{feature("F18-025")} 的目标查询返回固定空值，不能据此判定已有可用目标管理。{feature("F20-001")} 的终端没有启用。

## 如何读测试证据

{grades}

各列按同一批功能独立计算，不能相加。综合按最强已登记证据展示。主线列含独立前端和模拟后端。Rust 列只计算固定快照中 Rust 专用文件的测试关联。[排序和升级专项](crosscheck.md#会话排序与原版接口回归)与[外观探针](crosscheck.md#原版设置面板兼容性)分别展示。共享前端或 Python 通过结果不计入 Rust。反向匹配的测试声明单独标记。若用例只核对夹具或相邻行为，功能只记间接关联。[证据范围](evidence-scope.psv)逐项说明限制。

实现判定中的「待核实」只用于暂不能判断代码状态的条目。另有 **{s["open"]} 组运行条件或专项证据**待核实，见 [专项列表](crosscheck.md#待核实场景) 和 [逐项明细](open.csv)。其中包括尚未完成的 Windows 和 Apple Silicon 实机验证。

## 基线与记录

| 对象 | 固定提交 | 范围 |
| --- | --- | --- |
| 主线 | `{BASE["main"]}` | {s["files"]["main"]} 个受控文件，含文档、模板、资源和历史保留项 |
| `feature/rust-rc-backend` | `{BASE["rust"]}` | 增量扫描 {s["files"]["rust"]} 个文件，另列 [{u["support"]} 个旧清单及工具](support-files.csv)，公共路径比对 Git 对象 |

[文件表](files.csv) · [接口入口](interfaces.csv) · [WebSocket](websocket.csv) · [原生协议](protocol.csv) · [数据库迁移](migrations.csv) · [控件与后台](controls.csv) · [测试用例](tests.csv) · [完整核销明细](code-units.csv.gz) · [机器统计](stats.json)

行为描述的唯一维护源是 [各域的结构化条目](domains/)。若同步基线，先用 [差异工具](../../scripts/feature-inventory/diff.py) 比对新增、修改和删除，保留既有编号，再根据 [编写和复核步骤](AUTHORING.md) 更新证据及报告。两个独立工作区的责任边界见 [并行交接](../rust-parallel-handoff.md)。
"""


def gaps(r):
    s = r.stats
    counts = s["http"]
    matrix = md_table(
        ["编号", "功能域", "总数", *STATUS, "需补齐或核实", "分组"],
        (
            [
                f"[{k}](domains/{k}.psv)",
                area["name"],
                area["all"],
                *[area["status"][name] for name in STATUS],
                area["gaps"],
                area["priority"],
            ]
            for k, area in s["domain"].items()
        ),
    )
    stages = []
    for key, name, domains, deps, desc, exit_rule in r.plan:
        ranking = domains.split(",")
        items = [row for row in r.rows if row[0][:3] in ranking and row[9] in GAPS]
        stages.append(
            [key, name, len(items), deps if deps != "-" else "起点", "、".join(ranking), desc, exit_rule]
        )
    require_gap = sum(int(stage[2]) for stage in stages)
    if require_gap != s["gaps"]:
        raise ValueError("迁移分组重复或缺失")
    plan = md_table(["顺序", "工作范围", "待处理", "依赖", "功能域", "安排", "退出条件"], stages)
    focus = "F01-001 F04-009 F08-005 F09-002 F09-006 F14-020 F14-025 F12-001 F12-002 F12-003 F12-004 F12-005 F12-006 F12-007 F12-008 F12-009 F12-010 F15-022 F15-026 F15-036 F15-045 F10-006 F10-002 F11-007 F16-002 F18-025 F20-001 F23-016 F23-028 F24-052".split()
    pilot = md_table(
        ["编号", "首期路径与边界", "判定", "Rust 差异或依据", "专项证据"],
        ([feature(k), r.by_id[k][1], r.by_id[k][9], r.by_id[k][11], r.meta[k][2]] for k in focus),
    )
    exceptions = md_table(
        ["编号", "条目", "原因"], ([feature(row[0]), row[1], row[11]] for row in r.rows if row[9] == "不适用")
    )
    return f"""# Rust 迁移差距与验收顺序

{note(r)}

[离线筛选差距](index.html#gaps) · [逐项差距表](gaps.csv) · [全部功能](features.csv) · [未核实项](open.csv)

固定 Rust 版本可以从命令行启动并托管原版工作台，已支持部分核心会话操作。以主线行为计，**{s["status"]["部分实现"]} 项部分实现、{s["status"]["占位实现"]} 项占位、{s["status"]["未实现"]} 项未实现、{s["status"]["待核实"]} 项实现状态待核实**，合计 {s["gaps"]} 项需继续处理。其余分为已有实现、前端直接复用和无需迁移。每一项的位置、原因和验收条件见表格或网页。未开展本轮之外的补功能或发布。

## 首期可用范围

**先恢复原版工作台的写入兼容性。** {feature("F21-030")} 和 {feature("F21-031")} 的新保存方法尚未注册，原版 Rust 冒烟中止。单目标也走新接口。先补齐鉴权及明确的未支持响应，再核对账号、删除标记、分区、容量和修订，整组提交后才通知。只有真实保存、回读和冲突回滚都符合预期，才能算换位可用。

{feature("F21-001")} 的 `PUT /api/v2/appearance` 在新工作台携带任一菜单字段时仍返回 422。保留严格校验，补齐两区列表、区分缺省与显式清空、同修订写入和按主体发出通知。结合 {feature("F21-085")}、{feature("F21-088")} 和 {feature("F21-092")} 验证丢回执、旧客户端与提醒撤回。

本轮增加 {s["upgrade"]["categories"]["新增"]} 个行为编号。其中 {s["upgrade"]["newStatus"]["前端直接复用"]} 项可直接复用工作台及其构建，其他条目包括 {feature("F21-128")} 的多目标事务、{feature("F21-129")} 的隐藏位置保留、{feature("F13-029")} 的图片解码限制和 {feature("F24-142")} 的离线升级入口。首期只用新目录。详见 [逐项变化](updates/{r.upgrade.key}-features.csv)。

**优先核对多设备写入和原生交互边界。** Linux 隔离双客户端能够演示发送、指定轮次追加、审批、提问、手动恢复。仍需补齐目录及写出前授权复核、回执与重连语义、增量恢复、交互边界，并在两个新平台复验。真实 Windows 和 macOS 运行结论保留在[待核实场景](crosscheck.md#待核实场景)。

{pilot}

## 路由与行为分别计数

- 主线 {s["httpPaths"]} 条 OpenAPI 路径共 {sum(counts.values())} 个方法。Rust 已注册 {sum(counts.values()) - counts["未注册"]} 个，包括 {counts["占位响应"]} 个类型化占位、{counts["明确拒绝"]} 个明确拒绝、{counts["显式部分"]} 个自报缺项和 {counts["注册"]} 个其余处理器。另有 {counts["未注册"]} 个未注册方法。处理器还需核对鉴权、数据、竞态和失败行为。
- 工作台事件通道已有处理，缺少 `transcriptRecoveryV1` 等能力。独立 SSH 终端通道未启用。消息、二进制、关闭和控制边界按 [WebSocket 表](websocket.csv) 单独跟踪。
- `POST /api/v2/enroll-macos-ssh` 是 Rust 扩展，不在主线 {sum(counts.values())} 项中。原版工作台新增 SSH 连接时可使用已配置的 Mac 主机公钥，手动选择系统的首次确认框仅列出 Linux 和 Windows。独立登记扩展的模拟结果不能证明 Mac 真机或全部互联方向可用。
- 共用界面本身的显示和交互可以直接复用。其输入来源缺失时，具体用户路径仍可能不可用，例如摘要不含 `lastAgentVersion` 时未读筛选和自动已读受影响。参见 {feature("F09-029")}、{feature("F21-027")} 和 {feature("F21-029")}。

## 各域实现分布

{matrix}

## 建议顺序

按依赖和风险组织，非工期或已授权的开发计划。P0 的基本保护和 P1 的平台验证贯穿后续工作，先闭合表中首期路径，再扩大到完整主线范围。每项只按所属功能域计一次，跨域验收可复用相同编号。

{plan}

## 无需按主线原样迁移的特例

{exceptions}

未启动生产服务验证、旧库接管或正式发行。需要补测的情况见 [运行与差异记录](crosscheck.md)，源位置按文件所在的固定提交解释。
"""


def coverage(r):
    s = r.stats
    main, rs = s["counts"]["main"], s["counts"]["rust"]
    routes = sum(s["http"].values())
    eligible = s["controls"]
    cases = s["kinds"]["test"]
    asserts = s["kinds"]["assert"]
    ws = s["ws"]
    basis = md_table(
        ["依据", "主线单元", "Rust 增量单元", "解释"],
        (
            [key, s["basis"]["main"].get(key, 0), s["basis"]["rust"].get(key, 0), description]
            for key, description in EVIDENCE_LABEL.items()
        ),
    )
    kind_table = md_table(
        ["单元", "主线", "Rust 新增文件", "合计"],
        ([k, main.get(k, 0), rs.get(k, 0), n] for k, n in s["kinds"].items()),
    )
    files = md_table(
        ["范围", "文件", "单元", "关联功能或明确用途"],
        (
            [name, s["files"][k], f"{s['units'][k]:,}", f"{sum(s['basis'][k].values()):,}"]
            for k, name in [
                ("main", "主线全树"),
                ("backend/", "其中 backend/"),
                ("frontend/src/", "其中 frontend/src/"),
                ("tests/", "其中 tests/"),
                ("frontend/tests/", "其中 frontend/tests/"),
                ("rust", "仅 Rust 基线新增文件"),
            ]
        ),
    )
    return f"""# 代码核销与覆盖报告

{note(r)}

主线 **{s["files"]["main"]}/{BASE["files"]}** 个文件完成分类。含 Rust 新增文件共有 {s["totalFiles"]} 个路径和 {s["totalUnits"]:,} 个扫描单元，{s["direct"]:,} 个带一个或多个功能编号，{s["totalUnits"] - s["direct"]:,} 个记录辅助、共用或独立用途。按当前识别规则，未归类 **{s["unclassified"]}** 个。代码归类覆盖率只描述盘点账目，不能用来估算测试执行覆盖率或所有行为已被证明。

[文件与 Git 对象](files.csv) · [完整单元表](code-units.csv.gz) · [控件和后台入口](controls.csv) · [测试用例](tests.csv) · [原始统计](stats.json)

## 覆盖边界

{files}

- 两棵树分别导出并逐文件对照 Git blob。主线所有文件都在文件表中，包括二进制资源、生成物和无提取单元的说明文件。同路径以主线版本为准，列出双方对象。后端基线与主线的同名差异为忽略文件、README 和三份导航或交接文档，前后端及测试一致。
- 后端基线共 {s["totalFiles"] + s["upgrade"]["support"]} 个文件。{s["files"]["main"]} 个主线文件与 {s["files"]["rust"]} 个增量文件参与功能盘点。其余 {s["upgrade"]["support"]} 个仅存在于后端分支的旧版盘点工具和资料[逐文件核对 Git 对象](support-files.csv)，避免对上版清单递归提取。另见[主线文件变化](updates/{r.upgrade.key}-files.csv)与[逐提交记录](updates/{r.upgrade.key}-commits.csv)。
- 主线 `backend/` 有 {s["units"]["backend/"]:,} 个单元，{s["basis"]["backend/"].get("专用", 0)} 个位于保留或技术排除区段，其余都有关联编号。主线前端识别 {eligible["control"]} 个可操作元素或语义控件、{eligible["event"]} 个事件或双向绑定、{eligible["network"]} 个网络调用及其封装，共 {sum(eligible.values()):,} 处，{s["explicitControlBindings"]:,} 处有区段关联。一个控件可产生多处登记，一次 HTTP 请求也可能经过多个封装。Web Locks 的同名 request 只作浏览器协调调用登记。可见文案、条件、组件、存储、生命周期钩子、媒体规则和工作线程另行查验。
- 按装饰器和 OpenAPI 对比 {s["httpPaths"]} 条路径，**{routes}/{BASE["operations"]}** 个 HTTP 操作全部关联。还检查了 8 个公开 GET、1 个静态挂载和 2 个 WebSocket 通道。Rust 扩展单独登记。详见 [接口表](interfaces.csv)。
- 契约声明 {ws["events"]["types"]} 种工作台消息和 {ws["terminal"]["types"]} 种终端消息，加上控制及传输边界共 [记录 {len(r.channels)} 项](websocket.csv)。[原生协议表](protocol.csv) 登记 {len(r.protocol)} 个去重名称，含辅助脚本、探测名和消息标记。它与官方 schema 的抽样核验分母不同。
- [迁移表](migrations.csv) 按版本核查 {len(r.migrations)} 次变更，包含外部常量、动态触发器和历史表。建库 SQL 相同不代表旧库升级、运行时代码或回滚路径相同。命令、配置、工作流与后台调度同时列在 [专项单元表](controls.csv)。
- {cases:,} 个测试声明或注册位置中，{s["testsWithIDs"]:,} 个关联功能，其余 {cases - s["testsWithIDs"]} 个为旧推送入口的退役负例及 Rust 占位表的一致性检查。{asserts:,} 个断言类单元中有 {s["assertionsWithIDs"]:,} 个与功能关联，其他按[共用测试用途](helpers.psv)或[独立区段](exclusions.psv)解释。断言类含断言辅助调用，未把每个调用算作独立测试。未确认的实际执行情况见[交叉核查](crosscheck.md)。

## 归属的强弱

{basis}

使用 {s["bindingRanges"]:,} 个多对多区段和 {s["exceptions"]} 个逐段说明。编号可共享。模板事件、控件和网络入口要求显式区段，后端函数和命令要求编号或独立理由。函数内部通常按区段、锚点、同名调用或最近的已确认函数分类。辅助说明覆盖共用样式、模块声明、表达式、测试准备与文档标题等。单元表展示的是归属和复核线索，不能据此断言运行时一定经过对应路径。

## 独立复查

[反查脚本](../../scripts/feature-inventory/reverse_check.py) 直接读取 Git 对象和导出物，独立核对路由与 Rust HTTP 占位表、WebSocket 方向、Python 声明与调用位置、Vue 事件与常见交互标签、命令行参数、用例、关联编号和导出内容。它不读取扫描缓存，也不调用生成器。代码位置可追溯不等于运行时分支全部验证。

## 识别方法与局限

1. 在 `.local/feature-inventory/` 下建立固定提交的独立快照。扫描结果先登记为待分类，按证据逐步核销，始终保留原始文件。[文件用途](scope.psv) 和[手工区段](bindings/)彼此独立。
2. Python 用 AST，Vue 使用 SFC 与模板编译器，TypeScript 和 JavaScript 使用 TypeScript 编译器，样式使用 PostCSS。先从前端入口追到 HTTP、WSS、业务和存储，再从后台任务、未直接出现在界面的 API、错误与运维路径反查。单元允许重叠，同一行的不同调用分别保留。
3. Rust、Shell、工作流、SQL、配置和文档采用行规则及人工核对，Rust 函数边界依赖当前排版。用路由表、编译后 `--list-stubs` 输出、原生声明、数据库脚本、测试和文档另行交叉核查。核查工具不会执行候选提交的产品代码。
4. 调用归属依赖静态名字和位置。动态绑定、外部程序、原生版本差异、浏览器布局、真实硬件和罕见竞态仍需专项验证。文件哈希与行号在给定两棵树内才有意义。单元序号只对本快照有效，长期标识使用功能编号。

## 分类型统计

{kind_table}
"""


def crosscheck(r):
    order_probes = md_table(
        ["编号", "操作", "Rust 隔离观察"],
        ([feature(k), r.by_id[k][1], v] for k, v in r.order_observations.items()),
    )
    probes = md_table(
        ["编号", "操作", "Rust 隔离观察"], ([feature(k), r.by_id[k][1], v] for k, v in r.observations.items())
    )
    run_rows = md_table(
        ["批次", "范围与环境", "结果", "命令或方法", "观察及限制"],
        (
            [code, side + " · " + env, state, f"`{command}`" if command != "无" else "无", why]
            for code, (side, env, state, command, why) in r.proof.runs.items()
        ),
    )
    checks = md_table(
        ["类型", "主题与编号", "资料或测试", "现有行为与处理", "核对位置"],
        (
            [kind, title + " " + codes, declared, actual, "、".join(f"`{p}`" for p in refs.split(";"))]
            for kind, codes, title, declared, actual, refs in r.findings
        ),
    )
    pending = md_table(
        ["类别", "场景", "关联编号", "缺少的证据", "建议验收"],
        ([kind, title, codes, why, how] for kind, title, codes, why, how in r.open),
    )
    result = r.proof.results
    reg = result["definitions"]
    tap = result["tapExecutions"]
    tests = result["skipped"]
    skipped = md_table(
        ["跳过位置", "用例", "关联编号"],
        (
            [f"`{name}`", f"`{x.name}`", ",".join(sorted(x.ids))]
            for name in tests
            for x in [r.ledger.symbol(name.split(":")[0], int(name.split(":")[1]), True)]
        ),
    )
    return f"""# 交叉核查与验证边界

{note(r)}

[核查范围](coverage.md) · [批次原始登记](runs.psv) · [去敏摘要](results.json) · [测试注册位置](tests.csv) · [逐项关联](evidence.csv) · [待核实明细](open.csv)

## 证据读法

本轮环境为 {result["environment"]}。使用隔离测试账号、临时目录、合成模型或模拟响应，永久删除只核查合成测试。没有接管真实用户会话或操作生产服务。真实 Linux、跨平台模拟和未运行项必须分别判读。

- Python 发现 {reg["PY"]["count"]} 项，通过 {reg["PY"]["count"] - len(tests)} 项，{len(tests)} 项跳过。通过与跳过按模块、类和方法匹配。Rust 具名测试 {reg["RS"]["count"]} 项通过。
- 前端有 {reg["WEB"]["count"] + reg["WSUI"]["count"] + reg["SW"]["count"]} 处 TAP 注册，领域等分组实际执行 {tap["WEB"]} 项，工作台 {tap["WSUI"]} 项，共 {tap["WEB"] + tap["WSUI"]} 项。参数化测试按标题或唯一最长固定前缀关联。工作台已导入通知工作线程用例，单独复验不再累加。另有单独运行的浏览器场景和 {reg["RCPT"]["count"]} 个跨端回执探针。
- 保留具名用例和参数组的对应关系。单独脚本只记录整组通过。间接导入或仅有辅助代码时按实际证据降低等级。未运行指本批没有可对应的运行记录。一次通过不能外推到同功能全部保护分支。Rust 拒绝测试通过只能证明该项拒绝行为。
- [逐项测试表](evidence.csv) 用同一编号关联多个来源。[用例登记](tests.csv)的功能编号合并了声明处的区段关联和用例内部的直接引用。用例通过只说明该测试自身的断言成立，与具体功能的关联强度另见关联限制。若无直接测试，主表明确标记。批次说明是执行摘要，不要求在生产目录运行。完整日志和运行时数据均未收入仓库。

## 验证批次

原版 Rust 冒烟在排序方法上失败。补测、排序和外观探针分批列出。主线 `{r.upgrade.key}` 上，工作台原入口串行与按 34 个文件分组运行各通过 374 项，含原先波动的触摸排序用例。手机交互文件在 Chromium、WebKit 和 Firefox 各通过 3 项。打包及发行专项 27 项包含于 Python 回归，以上重跑不另计用例。三种浏览器各自执行主线六个跨端场景，均通过。上轮计划同步首测超时保留在[历史记录](updates/7fa96714.md)。

**较早批次的触摸排序有波动。** `3e168c4a` 的两组前端测试曾在构建完成前启动，缺少静态目录。构建完成后的 Chromium 工作台串行运行 374 项，通过 373 项、超时 1 项。按相同 34 个文件分组重跑全部通过。触摸排序单独跑一次通过，随后 10 次里有 1 次同处超时。`{r.upgrade.key}` 的[分页对照](../../scripts/feature-inventory/probe-touch-order.mjs)确认，列表可以在提前读取下一页后有 4 行。此时置顶两行顺序与刷新保存仍正确，原测试要求的 3 行总数不再成立。详见[本轮分析](updates/{r.upgrade.key}.md)。原始失败和额外复测不相互抵消，用例声明只统计一次。

{run_rows}

无障碍扫描保留的人工检查项为 {", ".join(f"`{key}`" for key in result["accessibilityIncomplete"])}。WebKit 运行在 Linux，未以此认定 Safari 或 macOS 实机验收通过。

## 会话排序与原版接口回归

原版 [Rust 接口检查](../../scripts/rust_stubs.py)要求匿名访问每个受保护方法返回 401。在 `PATCH /api/v2/session-order` 收到 405 后中止。[独立补测](../../scripts/feature-inventory/probe_routes.py)逐一核对全部 {sum(r.stats["http"].values())} 个方法，只有排序与预期不同，再单独执行可运行的子场景。整组状态仍为未通过。

[原版页面操作](../../scripts/feature-inventory/probe-order.mjs)与[服务回读](../../scripts/feature-inventory/probe_order.py)使用两条历史行。双目标情形让两行使用同一个原生会话 ID。请求都能通过主线请求模型校验，失败后按目标读取偏好恢复，没有调用历史恢复、新建或发送。

{order_probes}

主线另有四组隔离补测，不计入主线单测声明总数。

- [排序超时与并发名额](../../scripts/feature-inventory/probe_order_timeout.py)使用原计时设置和模拟原生传输。整次排序在 {result["supplementary"]["timeout"][0]["elapsedMs"] / 1000:.3f} 秒返回 503。目标占满时，另一笔排序等待 {result["supplementary"]["timeout"][1]["waitMs"]} 毫秒收到 429，空闲目标仍可读。两次拒绝均未改动偏好，名额最终全部释放。

- [排序边界](../../scripts/feature-inventory/probe_order_limits.py)共 9 组。目标在初检时已离线、保留缓存换号、两种容量上限、临提交时账号变更或退出、安全整数耗尽均为 409。目录读取中连接异常为 503。8 组拒绝均未改变主库偏好、修订或管理器唤醒次数。另用旧数组 A、H 并按 B、A 提交，实际读回 B、H、A。未统计真实网络帧数。
- [离线升级准备](../../scripts/feature-inventory/probe_upgrade.py)核对结构 20 至 25，每种版本分有无个人库两种情形。8 组旧库成功准备为结构 25 并保持隔离，4 组边界拒绝。仅核验合成副本，未启用副本或执行正式包升级。

- [前版首页比对](../../scripts/feature-inventory/probe_predecessor.py)在私有副本使用三版工作台构建。旧包首页只多一个匹配的构建标记时校验通过。提交、两份摘要、标记或其他字节不同的 {len(result["predecessor"]["rejected"])} 种对照均被拒绝。只调用打包脚本和校验函数，未安装或运行旧包。

## 原版设置面板兼容性

使用 [Chromium 交互](../../scripts/feature-inventory/probe-appearance.mjs) 和 [回读探针](../../scripts/feature-inventory/probe_appearance.py) 在合并后的 Linux 可执行文件上核验。每次只改一个设置，重开面板检查服务器结果。另用 HTTP 对照提交区分修订过期与字段拒收。仅测设置保存，未实际投递通知或操作真实会话。这组探针由盘点工具新增，不改变两棵固定 Git 树的测试注册数量及通过等级。

{probes}

## 平台跳过位置

{skipped}

## 文档、声明与实际实现

以下 {len(r.findings)} 项需结合适用版本、测试目的或运行分支解释。主线支持状态以固定版本的有效实现为准。引用默认以仓库根目录为起点。

{checks}

## 待核实场景

下列 {len(r.open)} 组包含高风险或特定平台情形。与实现状态分开计算。[明细表](open.csv) 还列出所有尚无具名通过用例的行为，同一个编号可能既有专项限制又需补测试。

{pending}
"""
