# 来源、完整性与主线变化

[017 对照](verification.md#rules-017)保留原始归属和源位置。联调决策提交只用于追溯规则，未作为产品实现提交。

<a id="int-054-preflight"></a>

## INT-054 · 610d865a

INT-054 旧回归在点击前覆盖全部控制响应，普通刷新可能抢先使确认失效。按实际调用补齐读取关系，保留原始验收结论。 以 `610d865a7026540403bf17738eef4229339bfad5` 为准。[F11-023](../features/F11.md#f11-023)、[F11-024](../features/F11.md#f11-024)、[F11-025](../features/F11.md#f11-025)、[F11-030](../features/F11.md#f11-030)、[F13-010](../features/F13.md#f13-010)、[W16-160](../interactions/W16-02.md#w16-160)、[W16-161](../interactions/W16-02.md#w16-161)、[W16-162](../interactions/W16-02.md#w16-162)、[W16-163](../interactions/W16-02.md#w16-163)、[W16-178](../interactions/W16-02.md#w16-178)、[W16-179](../interactions/W16-02.md#w16-179)、[W16-186](../interactions/W16-02.md#w16-186)、[W16-189](../interactions/W16-02.md#w16-189)、[W16-192](../interactions/W16-02.md#w16-192)、[W16-238](../interactions/W16-03.md#w16-238)。历史断言、Rust 快照及来源保留原提交，新增[验证和限制](verification.md#int-054-preflight)单独记录。

<a id="int-048"></a>

## INT-048 · c2b71612

INT-048 复核控制期间短暂露出的断开前目录行会误触发清理和静默读取。 以 `c2b71612791fe4865ad1e2417ad61a268f38d250` 为准。[F18-058](../features/F18.md#f18-058)、[W19-282](../interactions/W19-03.md#w19-282)。历史断言、Rust 快照及来源保留原提交，新增[验证和限制](verification.md#int-048)单独记录。

<a id="int-054-budget"></a>

## INT-054 · bbe2dd90

INT-054 原版上传新增约束使 JS/CSS 总量和工作台含控制器的 gzip 合计超过原预算。分开核对增量与最终产物。 以 `bbe2dd90640d035db860f544ba9e07bf56dba507` 为准。[F24-098](../features/F24.md#f24-098)。历史断言、Rust 快照及来源保留原提交，新增[验证和限制](verification.md#int-054-budget)单独记录。

<a id="int-006"></a>

## INT-006 · 098a0445

INT-006 直接保存成功和版本冲突后重读相同列表都只能确认原提交。 以 `098a044597d59b95ac1a963c539bb341634911a4` 为准。[F21-034](../features/F21.md#f21-034)、[F21-035](../features/F21.md#f21-035)、[F21-040](../features/F21.md#f21-040)、[W15-131](../interactions/W15-02.md#w15-131)、[W15-158](../interactions/W15-02.md#w15-158)、[W15-165](../interactions/W15-02.md#w15-165)。历史断言、Rust 快照及来源保留原提交，新增[验证和限制](verification.md#int-006)单独记录。

<a id="int-054"></a>

## INT-054 · a8653eed

INT-054 避免旧控制响应遮住已变化的列表目录并错误放行上传。 以 `a8653eed4bbdce85d55fce787028794b46df135b` 为准。[F11-023](../features/F11.md#f11-023)、[F11-024](../features/F11.md#f11-024)、[F11-025](../features/F11.md#f11-025)、[F13-010](../features/F13.md#f13-010)、[W16-160](../interactions/W16-02.md#w16-160)、[W16-161](../interactions/W16-02.md#w16-161)、[W16-162](../interactions/W16-02.md#w16-162)、[W16-163](../interactions/W16-02.md#w16-163)、[W16-178](../interactions/W16-02.md#w16-178)、[W16-179](../interactions/W16-02.md#w16-179)、[W16-186](../interactions/W16-02.md#w16-186)、[W16-238](../interactions/W16-03.md#w16-238)。历史断言、Rust 快照及来源保留原提交，新增[验证和限制](verification.md#int-054)单独记录。

<a id="int-055"></a>

## INT-055 · 909da767

INT-055 堵住最后一次目录读取与服务收件之间换目录造成的错写。 以 `909da767878069954a27dff3ed4c753a3ab77c87` 为准。[F11-023](../features/F11.md#f11-023)、[F11-024](../features/F11.md#f11-024)、[F11-025](../features/F11.md#f11-025)、[F11-027](../features/F11.md#f11-027)、[F11-030](../features/F11.md#f11-030)、[F11-033](../features/F11.md#f11-033)、[F11-035](../features/F11.md#f11-035)、[F13-010](../features/F13.md#f13-010)、[W16-154](../interactions/W16-02.md#w16-154)、[W16-160](../interactions/W16-02.md#w16-160)、[W16-161](../interactions/W16-02.md#w16-161)、[W16-162](../interactions/W16-02.md#w16-162)、[W16-163](../interactions/W16-02.md#w16-163)、[W16-169](../interactions/W16-02.md#w16-169)、[W16-178](../interactions/W16-02.md#w16-178)、[W16-179](../interactions/W16-02.md#w16-179)、[W16-185](../interactions/W16-02.md#w16-185)、[W16-186](../interactions/W16-02.md#w16-186)、[W16-201](../interactions/W16-03.md#w16-201)、[W16-202](../interactions/W16-03.md#w16-202)、[W16-237](../interactions/W16-03.md#w16-237)、[W16-238](../interactions/W16-03.md#w16-238)。历史断言、Rust 快照及来源保留原提交，新增[验证和限制](verification.md#int-055)单独记录。

## Devtool 0.35.14 · d8721926

[F24-094](../features/F24.md#f24-094) 的中断行为按 `d8721926060150c428c76cb769e4542869a39e96` 读取。修复中断后旧任务仍能写入同一输出目录的问题。宿主进程组由 Devtool 停止，容器由 RC 单独回收。两份工作流同步固定工具版本和摘要，F24-102 的发布条件与 F24-103 的测试范围不变。见[本次验证](verification.md#devtool-03514)。

## 联调夹具 · a7006493

[F24-094](../features/F24.md#f24-094) 的检查位置按 `a7006493c49558bb54a8fc8c74545192607ac4b3` 读取。保留历史批次的旧任务清单。已接入 Devtool 的后端须有 Web 测试脚本、公共任务及 A、C 配置，缺项、新旧布局混用或链接替代文件均拒绝。[本次验证](verification.md#matrix-fixtures)与原有候选、CI 记录分开。

## CI 宿主环境 · db5371f1

[F24-103](../features/F24.md#f24-103) 按 `db5371f17a156575b43a7178c18322c8baf95f18` 更新，[F24-102](../features/F24.md#f24-102) 仅新增检查位置。[定义与位置](../changes/definitions.jsonl)保留上版 `eeeaea9b` 的条件和引用。固定 CI 测试作业的宿主系统，保留 Python 3.13.5、原版构建配置和容器内任务。[托管作业与本地回归](verification.md#ci-runner)分开记录。

## 构建框架增量 · eeeaea9b

从 `9b68fa97` 起逐笔核对到 `eeeaea9b8fbbd3bd0fbc4d6df5ebfd0ab1e7fe11`。[提交清单](../changes/main-commits.jsonl)按原提交记录文档、工具、实现及验证。本轮核对 22 项功能和 1 条交互，沿用原编号。[专项验证](verification.md#build-framework)分别列出实测和未覆盖范围。F15-015 和 W18-565 只调整测试。HTTP、WebSocket、原生协议、数据迁移、交互归属、Rust 评审快照及 940 项任务的顺序保持不变。

[旧位置](../changes/prior-pointers.jsonl)保留原始区间。[定义变更](../changes/definitions.jsonl)分别说明构建行为、测试修正和单纯定位调整。工作区候选限制见 [F24-094](../features/F24.md#f24-094)，当前原版任务入口与检查分组见 [F24-103](../features/F24.md#f24-103)。

## 此前增量 · 6cf115d1

手机交互浮窗保留摘要并按高度上移。偏好读取独立核对账号，15 秒超时，普通目录读取超时后静默补读一次。 [本轮核对](verification.md#mobile-preferences)覆盖 6 个 F 和 12 个 W，未修改协议及数据格式。

## 此前增量 · d2da14d9

从清单提交 `96bfb982` 开始，按[六笔产品提交](../changes/main-commits.jsonl)核对工作计划、会话高亮和审批焦点。后续纯清单提交不改变产品基线。[逐项对照](verification.md#plan-delta)覆盖 14 个 F 和 50 个 W，重复修改沿用同一编号。原始源码位置和运行证据仍按原提交查阅。

## 此前增量 · ee625a36

`1c5abab0` 只合入清单及导航。`259a3a1e` 调整 Linux 实例锁核对。`ee625a36` 更新产品，工作计划内可在首个阶段标题右侧切换顺序并同步。手机会话左滑默认进入工作计划，可选择会话菜单。三个聊天快捷控件可分别隐藏。 新增 [F21-140](../features/F21.md#f21-140)、[F21-141](../features/F21.md#f21-141)、[W07-428](../interactions/W07-05.md#w07-428)、[W07-429](../interactions/W07-05.md#w07-429) 和 [W24-789](../interactions/W24-08.md#w24-789) 至 [W24-794](../interactions/W24-08.md#w24-794)。完整记录见[提交表](../changes/main-commits.jsonl)、[定义变更](../changes/definitions.jsonl)与[验证边界](verification.md#preferences-delta)。

以下为首次盘点的历史范围。

[首页](../README.md) · [固定提交及摘要](../baseline.json) · [源码反查](coverage.md) · [运行验证](verification.md) · [维护规范](../MAINTENANCE.md)

## 版本与范围

起始讨论引用主线 `389eb62c`。独立克隆从 `4dcfcc59` 建立。正式清单对应合入之前的 `014c2f5eda702034bb99d0baa256d1490f14c9c3`。从功能基线 `d2af81d9` 到本次核对共 11 个主线提交，以下逐笔列出。此前已有的版本号、发布记录或生产验证不构成本次隔离验收结果。

| 输入 | 版本 | 核对方法与结果 |
|---|---|---|
| [原始后端目录](../sources/backend-manifest.jsonl) | `76d85e70` | 179 份受控文件。24 域、1,424 个 F、935 个差距、7 个优先组、8 项项目参考。 |
| Rust 实现快照 | `f4d78516` | 从原始快照到后端冻结版，Rust 目录对象相同。 |
| [前端冻结稿](../sources/frontend-manifest.jsonl) | `97ec1c85` | 307 份受控文件。7,118 个 W 为待验收稿，旧证据属于 6,046 个 W。 |
| [前端完成稿](../sources/accepted-manifest.jsonl) | `c8322a9f` | 310 份受控文件。先核对验收提交 `8b78ab11`，再核对计划功能增量说明。 |
| 历史验收和新验收产品 | `427337c0` 和 `462e8e22` | 证据按产品快照分区。新验收对应的产品与交接版 `6b5d8622` 在相关产品树相同。 |

文件清单按固定对象列出路径、字节数和 SHA-256。三个目录清单自身的摘要记录在 baseline 的 sourceFiles 中。只导入已提交版本，分支工具和可执行代码留在原分支。[F24-154](../features/F24.md#f24-154) 将既有维护实例的端口标签归入历史核查记录，保留公开发行包与手动更新包前版不能混用的要求。

## 原始成果与纠偏

| 项目 | 核对结果 | 复查 |
|---|---|---|
| 原始 F | 1,424 个独立编号及名称，均能查回当前定义 | [初始 Rust 判定](../gaps/initial-rust.jsonl) · [逐项测试](../evidence/initial-verdicts.jsonl) |
| 原始差距 | 部分实现 371、占位 223、未实现 341，合计 935 | [原始任务](../gaps/original-935.jsonl) · [历史待核实](../gaps/historical-checks.jsonl) |
| 原始测试 | 1,466 个静态登记、4,149 条关联、34 条补充限制、41 个验证批次 | [登记](../evidence/initial-tests.jsonl) · [关联](../evidence/initial-evidence.jsonl) · [边界](../evidence/initial-boundaries.jsonl) · [批次](../evidence/backend/runs.jsonl) · [结果](../evidence/backend/summary.json) |
| 后端原有问题记录 | 版本、范围、权限、旧接口等 36 项，定位保留原批次语义 | [既有核查](../changes/backend-findings.jsonl) |
| 同名 | 19 组，4 组跨 F 与 W，6 组入口不同，9 组操作或阶段不同 | [同名判定](../changes/same-name.jsonl) |
| 文本重复 | 触发、条件、权限、结果和异常五栏相同的 268 组，涉及 655 条，按页面和操作对象分别保留 | [重复组](../changes/repeat.jsonl) |
| 同一业务不同表述 | 以业务操作和结果核对共用文件与入口，记录 283 项专门对照，不以名称或接口重合合并 | [语义核对](../changes/semantic-review.jsonl) |
| 业务与交互 | 7,150 条归属记录，含 8,386 条关系。生效关系 8,376 条，共 940 项 F 有生效交互，500 项按内部职责解释 | [映射](../mappings/interaction-feature.jsonl) · [独立职责](../mappings/independent.jsonl) |

### 前端两次验收

| 数据 | 历史交付 | 最新分支交付 |
|---|---:|---:|
| 交互定义及验收 | [6,046](../evidence/history/entries.jsonl) | [7,118](../evidence/accepted/entries.jsonl) |
| 断言与驱动口径 | 5,904 和 142 | 6,985 和 133 |
| 测试行位置及 Python 记录 | [5,580 和 716](../evidence/history/test-evidence.jsonl) | [6,705 和 779](../evidence/accepted/test-evidence.jsonl) |
| 原生控件 | [612](../evidence/history/control-evidence.jsonl) | [631](../evidence/accepted/control-evidence.jsonl) |
| API 映射 | [139](../evidence/history/api-index.jsonl) | [140](../evidence/accepted/api-index.jsonl) |
| 逐文件、分组和片段 | [326、1,205、19,335](../evidence/history/segments.jsonl) | [332、1,280、20,542](../evidence/accepted/segments.jsonl) |

历史 6,046 个编号全部保留。[首次冻结比较](../changes/w-delta.jsonl)识别新增 1,072、修订 520、仅引用变更 2,875。收到完成稿后复查[两个提交](../changes/frontend-commits.jsonl)。7,118 个编号和顺序未变，[25 条检查引用更新](../changes/frontend-accepted.jsonl)，其中 [W23-206](../interactions/W23-03.md#w23-206) 还明确点击刷新终端状态只核对状态，不发送输入字节。故[完成稿相对历史](../evidence/accepted/changes.jsonl)为新增 1,072、修订 521、仅引用变更 2,874。其余 2,651 条沿用，不能重复累加。另保留[文件变化](../evidence/accepted/changed-files.jsonl)。

分段证据按固定版本重新读取 Git 对象，核对整文件摘要，并按原顺序逐段计算片段摘要及字节总数。片段没有缺失或多余。旧稿中的验证编号只在原批次使用，[新版实测](verification.md)另行取证。

## 主线逐笔复核

| 提交 | 分类 | 文件数 | 范围与处理 |
|---|---|---:|---|
| `462e8e22` | 交互修改 | 5 | 非控件点击优先关闭浮窗，保护待办、手机阅读和草稿。旧消息区监听迁至工作台。 |
| `6b5d8622` | 文档交接 | 1 | 只记录计划收起与部署核对，不新增产品要求。 |
| `0b9a1577` | 行为、协议、存储和测试 | 33 | 三组计划操作、讨论与进度请求分流、阶段排序、同账号跨端同步与目标提示。调整前端资源预算。 |
| `e37625ba` | 文档交接 | 1 | 记录计划按钮与排序的部署核对。没有新增代码或新的验收结论。 |
| `c7d359a6` | 发布说明和测试 | 3 | 补记同版本重发，横屏测试等待会话身份确认后检查草稿还原。 |
| `389eb62c` | 测试同步 | 1 | 共享读取断开场景等待实际目录或正文请求暂停。不改变共享读取行为。 |
| `4dcfcc59` | 测试、持续集成和文档 | 8 | 等待控制读取后再检查草稿、待办修订与回执。两组前端测试按组保留 TAP 失败位置。无运行时变更。 |
| `c15d6312` | 测试同步 | 1 | 时间线缓存失效时等待新目标修订绑定，保留泄露检查。无产品修改。 |
| `4f89a7cf` | 交互、后端行为、测试与文档 | 25 | 计划三键改为单行，预检失效反馈与短屏确认弹窗独立。卸载等待门槛由 120 秒改为 75 秒，未卸载时在计划窗保留说明。未增加 HTTP 操作。 |
| `30ef79d1` | 测试与文档 | 4 | 改用实际时钟核对首屏历史请求 25 秒与 30 秒边界，不推进同页其他读取。记录计划功能的发布核对与分支交接。无运行时修改。 |
| `014c2f5e` | 文档与已有验证 | 3 | 补充怎样核对订阅终端的会话 ID、保留目标暂停状态及等待卸载的双端观察。无产品、测试或契约修改。 |

[完整文件和编号差异](../changes/main-commits.jsonl) · [定义变化](../changes/definitions.jsonl) · [原始定位](../changes/prior-pointers.jsonl) · [引用移动](../sources/relocations.jsonl)

共补记 8 项 F，新增 8 项 F 与 32 条 W。另外修订 105 次，记录 6 个被替换编号。一个编号可多次修订。同批引入的已有需求按核对时点归档，不能据此推断首次发布的日期。页面行为变化分为以下几类。

- [F18-110](../features/F18.md#f18-110) 补齐工作区点击收起、选区和交互控件例外。[F18-081](../features/F18.md#f18-081) 改为顶部按钮与输入区开关保持一致，[F18-109](../features/F18.md#f18-109) 记录窄屏三按钮布局。
- [F18-111](../features/F18.md#f18-111)、[F21-136](../features/F21.md#f21-136)、[F21-138](../features/F21.md#f21-138)、[F21-139](../features/F21.md#f21-139) 覆盖阶段展示顺序、偏好写入、旧客户端省略字段和同一主体多端更新。[H015](../reports/protocols.md#h015)、[H016](../reports/protocols.md#h016)、[E08](../reports/protocols.md#e08) 共同约束此行为。
- [F18-112](../features/F18.md#f18-112)、[F18-113](../features/F18.md#f18-113)、[F18-114](../features/F18.md#f18-114) 区分方案与阶段请求、按版本确认和创建目标提示。[F18-115](../features/F18.md#f18-115) 记录短屏确认层。[F18-077](../features/F18.md#f18-077) 的 75 秒是后端等待门槛，界面指引时长和恢复前置检查另看 [F18-076](../features/F18.md#f18-076)。

### 已替换交互

| 原编号 | 后继入口 |
|---|---|
| [W19-346](../interactions/W19-04.md#w19-346) | [W19-772](../interactions/W19-08.md#w19-772)、[W19-773](../interactions/W19-08.md#w19-773)、[W19-774](../interactions/W19-08.md#w19-774) |
| [W19-521](../interactions/W19-06.md#w19-521) | [W19-517](../interactions/W19-06.md#w19-517)、[W19-785](../interactions/W19-08.md#w19-785) |
| [W19-523](../interactions/W19-06.md#w19-523) | [W19-522](../interactions/W19-06.md#w19-522) |
| [W19-525](../interactions/W19-06.md#w19-525) | [W19-524](../interactions/W19-06.md#w19-524) |
| [W19-528](../interactions/W19-06.md#w19-528) | [W19-527](../interactions/W19-06.md#w19-527) |
| [W19-530](../interactions/W19-06.md#w19-530) | [W19-529](../interactions/W19-06.md#w19-529) |

### 仍须分场景核对

以下归属均有业务依据，但用户操作完成后的远端状态、焦点或时序仍须另验。没有把这些边界直接判为通过。

| 交互 | 业务 | 待核实内容 |
|---|---|---|
| [W05-103](../interactions/W05-02.md#w05-103) | [F05-066](../features/F05.md#f05-066) | 派发后关闭只证实本页撤销等待，远端是否已经完成登记需独立查看设备与申请记录。 |
| [W18-564](../interactions/W18-06.md#w18-564) | [F15-015](../features/F15.md#f15-015) | 旧版切换卡片后可能失焦。新版已在 Chromium 验证连续按 Esc 收起两题，实体设备和原入口消失的情况仍待复核。 |
| [W19-700](../interactions/W19-07.md#w19-700) | [F18-096](../features/F18.md#f18-096) | 复验同一范围重读清错，并确认同文案的操作失败仍然可见。 |
| [W24-767](../interactions/W24-08.md#w24-767) | [F21-060](../features/F21.md#f21-060) | 分测保存按钮重建与用户主动移焦，另测面板外 Esc。 |
| [W24-768](../interactions/W24-08.md#w24-768) | [F21-060](../features/F21.md#f21-060) | 核对两倍缩放时的按钮焦点和面板外 Esc，实机输入法仍待确认。 |
| [W24-776](../interactions/W24-08.md#w24-776) | [F22-008](../features/F22.md#f22-008) | 离开面板后浏览器仍可能发起本地订阅，不能据此推断服务端登记成功。 |
| [W24-781](../interactions/W24-08.md#w24-781) | [F24-010](../features/F24.md#f24-010) | 复验同修订失败只显示本次错误，区分服务器已换版。 |
