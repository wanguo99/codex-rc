# 数据字典与证据边界

## ee625a36 增量字段

- [当前主线](baseline.json)的 main、mainTree、mainFiles 对应该次产品提交（含此前已入库的清单文档）。分域、协议和验收记录有 revision 时按其完整提交核对，未改条目的主线指针仍按 `review014c2f5e` 查找。原始运行批次、分支专项和 Rust 快照按原版本查找。
- [增量文件](sources/delta.jsonl)按产品提交列出相对路径、Git 对象、字节数、摘要、直接引用和未直接归属的用途。原 [746 个文件](sources/files.jsonl)、控件绑定、分段及计数是合入前的全量审计。遇到同文件的不同版本，先核对具体条目的 revision 与旧指针。
- [手机会话偏好](contracts/chat-controls.jsonl)与[阶段顺序](contracts/plan-order.jsonl)按字段编号关联。操作 CSV 的个人偏好字段定义 JSON 使用数组。旧验收存于 previous，增量验证按 delta 指向[核对表](changes/verification.jsonl)。新增功能的“待核对”表示分支暂无本轮证据，原有 940 项任务保持原顺序。

[返回清单](README.md) · [维护约定](MAINTENANCE.md) · [固定提交](baseline.json)

功能按业务组织，交互按用户所在页面组织。[分类字典](domains.json)分别列出两组名称。前缀相同、数字相同或名称相近均不表示存在映射。通过稳定编号查找条目，顺序和行号只用于定位。

## 主表

| 文件 | 主键 | 维护内容 |
|---|---|---|
| [产品定义](features/) | F | 每个可独立验收的业务行为一条。名称、流程、前置条件、协议、数据、失败处理和验收标准分别记在 name、flow、when、protocol、data、failure、accept。 |
| [交互明细](interactions/) | W | name、screen、trigger 描述入口和操作。when、access 限定状态和身份。result、otherwise 记录结果与异常。scope、boundary 区分主流程、历史兼容、模拟条件、预留能力和其他边界。 |
| [接口](contracts/) | H、E、T、P 或方法与路径 | transport 标出直接处理的接口。requires 只表明依赖。examples 用于教程或适配器。事件和终端还需区分方向、帧名与握手控制。 |
| [关联](mappings/) | W → F | 允许多个入口归属同一业务，允许同一入口同时关联几项业务。接口索引另存。候选关系不可用作实现证据。 |
| [实现与源码](sources/) | 提交、路径、区间 | frontend、backend、sources、checks 均为定位。行号从 1 起，区间两端均包含。旧版本号保留在基线和变更表，分支专用验证文件只保留来源定位。 |
| [验收索引](acceptance/) | F 与 W | F 的 when、flow、accept、failure 分别给出条件、操作、预期及保护。关联 W 可细化按键、鼠标、触屏与权限场景。 |
| [证据](evidence/) | 批次与条目 | 一次执行只覆盖其断言、平台及产品提交。历史 V 和 Y 号在各自的验证批次内解析。控件事件只说明观察到触发。 |
| [差距](gaps/) | F 与评审批次 | Rust 的状态、实现位置、原因、优先级、依赖与参考方案单列。主线标准由产品定义描述。 |
| [变化](changes/) | 编号或提交 | 记录新行为、修订、拆分、废弃与引用移动。既有编号即使废弃也保留。 |

## 版本解释

- 所有 JSONL 文件采用 UTF-8，每行一个对象。空列表表示该维度没有直接引用。早期导入表中的短横线表示没有登记，不能推出功能不存在。
- 固定提交按 [基线表](baseline.json) 的键查找。featureBaseline 和 webSnapshot 是两套原始产品快照，webUpstream 包含相同产品的后续交接。rustSnapshot 是原始差距判定的实现快照，backend 和 frontend 是提交清单的分支版本。history 对应前一轮前端证据。main 对应本次产品核对。
- 交互对应多个业务时，按具体操作读取。某个操作绑定 HTTP 只表示可能经过该请求。权限失败、未发送、缓存和前端本地路径需要依照条目的条件复核。
- 同一条目可以同时有主线通过、Rust 缺口和实机待验。仅静态核对、触发观察、间接关联、整套通过、具名断言通过和实机验收分开登记。历史关联材料没有自动升级到当前版本。
- 阅读表和导出表由数据生成，在主表确定含义后同步更新。历史清单和专题对照作为证据保留，不参与日常重复编辑。

## 数据关系

| 问题 | 从哪里查 | 如何解释 |
|---|---|---|
| 找一项业务 | [F21 示例](features/F21.jsonl) | id 为主键，域为前三个字符。frontend、backend、checks 是数组。protocol 还可描述本地存储、生命周期和其他非网络入口。 |
| 找一个动作 | [W09 示例](interactions/W09.jsonl) | id 为主键。sources 记录实现。transport、requires、examples 分别描述操作编号的三种关系。未设置 life 的条目生效。已替换项在 successors 列出后继。 |
| 从交互回到功能 | [交互归属](mappings/interaction-feature.jsonl) | 以 W 为主键，features 依次列出 F。corroboration 与之逐项对齐，空子数组表示没有该类自动佐证，不能取代业务判断。可查[语义复核](changes/semantic-review.jsonl)、[独立职责](mappings/independent.jsonl)和[待核实点](mappings/review.jsonl)。 |
| 查操作由谁处理 | [操作归属](mappings/operations.jsonl) · [定义](contracts/web.jsonl) | owners 列负责项，alsoDeclaredBy 为其他声明。calls、requires、examples 是各类交互引用数，同一 W 可以在不同类别出现。handlers 为位置和处理符号。 |
| 对照 HTTP、事件和存储 | [路由](contracts/interfaces.jsonl) · [消息](contracts/websocket.jsonl) · [原生](contracts/protocol.jsonl) · [迁移](contracts/migrations.jsonl) | 原始表采用中文字段。方法与路径、通道与方向及消息、原生名称与类别、迁移版本分别用于检索。逗号分隔的 F 号为关联。单独的[设置字段](contracts/plan-order.jsonl)记录默认值、旧客户端省略、存储及事件。 |
| 看状态与先后 | [实现快照](gaps/rust-snapshot.jsonl) · [开发任务](gaps/tasks.jsonl) | 两表按 F 关联主表。order 是排期建议，priority 是 P0 至 P6 的分组，wave 是组内轮次。depends 为先核对项，joint 只要求联验。review 指向[评审主题](gaps/focus.jsonl)，不表示新需求。 |
| 追踪变化 | [主线提交](changes/main-commits.jsonl) · [定义变更](changes/definitions.jsonl) · [旧定位](changes/prior-pointers.jsonl) | 按提交和编号追溯。原始版本保留完整提交号。定位更替还见[源码位置移动](sources/relocations.jsonl)。 |

H001–H114 对应 HTTP。E00–E09 和 T00–T13 分别对应工作台和终端的控制与消息，P01–P02 为页面及资源。单个 P 编号可能有多个地址。排期组 P0–P6 使用一位数字，页面编号有两位，阅读和导入时不得丢掉前导零。

## 来源和固定版本

- [基线表](baseline.json)中的 review014c2f5eTree 与 review014c2f5eFiles 保留合入前的 Git 树及其文件数。initialMain 是创建清单工作区的提交。review 开头的版本为后续复核点。runtimeSnapshot 是本轮普通及控件观察使用的源码版本，相关文件与 review014c2f5e 一致。个别验证运行在更早快照，以每个批次的 product、tool 和 shared 为准。
- frontend 指首次冻结。frontendVerification 为 7,118 条交互完成验收的交付提交。frontendAccepted 是包含增量说明的最终前端提交。frontendAddendum 是增量说明核对到的主线版本。旧归档 history 与验收产品 webSnapshot 保留各自版本。不能用文档提交替代当时的产品提交。
- sourceFiles 中的 files 和 sha256 分别记录各份来源清单的条数和完整字节摘要。清单按 Git 路径逐条记载源文件的 blob、字节数、SHA-256。摘要包括 JSONL 最后一个换行。与当前分支的工作区无关。
- 本轮增量中的主线路径按 revision 查找，未变的旧指针按 review014c2f5e 查找。`docs/web-feature-inventory/` 的分支测试按 frontendAccepted 查找。`rust/`、Rust 专用脚本及后端原始核查材料按 backend 或标明的 rustSnapshot 查找。历史条目和证据中的行号遵循其所属版本。最新位置与历史指针不混用。
- [历史分段](evidence/history/segments.jsonl)与[完成稿分段](evidence/accepted/segments.jsonl)各按文件一条。groups 保留职责分组及交互编号。sites 的四列依次是起始行、终止行、类型和该位置的交互引用。bindings 和 platform 沿用前四列，末列只保留原始标注字符串的 UTF-8 字节 SHA-256，避免收录表达式。位置、类型及分组可直接查询。parts 七列依次为起始行、终止行、所属组起始行、原始字节数、SHA-256、引用及标签。按数组顺序累加字节数即可在对应 Git 文件中复算摘要。前端当前分段另见[源码覆盖报告](reports/coverage.md)。
- 原始检查与评审保留原列名和当时的编号。后端原始证据按 initial 文件和 [backend](evidence/backend/) 查找。前端历史与完成稿在 [history](evidence/history/) 与 [accepted](evidence/accepted/) 查找，分别含条目、API、控件和执行证据。历史交付可追溯，当前的产品定义只编辑分域表。

## 如何解释一次验证

[逐功能判定](acceptance/feature.jsonl)与[逐交互判定](acceptance/interaction.jsonl)的 verdict 为结论，scope 说明证据形式。没有在某个字段列出记录，表示本次没有按该口径纳入证据。以当前批次为例，按以下方式解析。

| 字段 | 对照数据 | 适用范围 |
|---|---|---|
| assertions、conditions、driver | [JS 位置](evidence/runtime/anchors.jsonl) · [普通副本](evidence/runtime/web.jsonl) | V 号按 check 记录找实际位置、套件、首行、断言行与次数，observed 单列条件。相同位置允许多个条目引用。 |
| unconfirmed | [逐条补查](acceptance/check-review.jsonl) | 未能直接归到一条用例或一次命中的位置。外围检查不计入直接证据。 |
| unit、skipped、rust | [Python](evidence/runtime/python.jsonl) · [Rust](evidence/runtime/rust.jsonl) | U、R 各自对应本次用例及原始位置。跳过、预期拒绝、验证占位均不推断正向业务成功。 |
| relatedPython、relatedRuns | [普通副本](evidence/runtime/web.jsonl) · [运行批次](evidence/runtime/runs.jsonl) | Y 对应 record 为 python 的 Web 相关用例。批次按 id 查实际版本、环境、结果、限制及重试。间接证据不能单独证明一条交互通过。 |
| supplement、review、follow | [补测](evidence/runtime/supplement.jsonl) · [关联复核](mappings/review.jsonl) | L 号对应只在隔离环境追加的检查。review 为需要单独判断的边界，follow 指向仍在使用的后继。 |
| suites、handlers | [操作判定](acceptance/operations.jsonl) | 按操作编号记录观察到的浏览器套件和 Python 处理路径。不能据此保证每种响应或每条分支都被覆盖。 |

[控件观察](evidence/runtime/observations.jsonl)首条是观察版本与探针摘要，其余每条以 site 连接[节点](sources/web-sites.jsonl)。[普通副本](evidence/runtime/web.jsonl)首条是运行环境，后续分 suite、check 和 python。两种副本分别校验输入，[等待时序复核](evidence/runtime/timing.json)不参与合并计数。执行时间使用 UTC，exit 表示当次进程退出码。压力专项的 errors 汇总失败阶段、HTTP 状态和出现次数，空数组表示本次未记录错误。包含失败后重试的批次须同时查看 result 与 boundary。

[问题记录](gaps/observed.jsonl)用 OBS 号关联功能、操作、主线或 Rust 位置、复现方法、实际与预期、条件限制及相关批次。它与 Rust 按 F 统计的任务表口径不同。一个问题可以影响多项业务，同一业务也可能涉及多个问题。
