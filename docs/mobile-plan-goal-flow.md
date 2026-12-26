# 从讨论到开发的手机工作流

2026-12-26 · **功能与使用说明**。此处记录开发版本和隔离测试结果。已部署版本请参看[部署交接](usr-local-deployment-handoff.md)。

**在同一条会话里讨论方案，确认目标后再开工。** 勾选输入框右上方的「Plan 模式」，直接用对话修订方案。收到完整方案后，点「查看计划」→「设置任务目标」，核对内容后点「按计划创建目标并开始」。随后可以在[工作计划与任务目标](user-guide.md#任务进度)中跟踪进度。

[终端用法](#终端里怎样用) · [手机界面](#手机界面) · [原生接口](#接入原生能力) · [异常处理](#中断和多端操作) · [Gateway 对照](#gateway-可借鉴的实现) · [隔离验证](#隔离验证)

## 终端里怎样用

1. 在当前 Codex CLI 会话空闲时输入 `/plan`，也可以带上第一句话，例如 `/plan 根据刚才的讨论，为大历史会话设计加载方案，先核实项目现状，再和我确认范围。` [官方命令说明](https://developers.openai.com/codex/cli/slash-commands/)
2. 直接对话。Codex 可以查看工程、调查现状、询问取舍，信息足够后给出方案。用户可以说「把手机切回后保留草稿和阅读位置也加进去」。[原生模板](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/collaboration-mode-templates/templates/plan.md#L124-L128)要求修订时给出完整替代方案。需求还不清楚时，可能先提问。进入模式本身不会替用户提出任务。
3. 出现实施选择时，想再改就选留在 Plan。想直接开发就选在原会话实施。Codex CLI 0.180.0 会切回普通模式并发送实施指令。另一个清空上下文后实施的选项会开新会话。[原生实施选项](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tui/src/chatwidget/plan_implementation.rs#L9-L92)
4. 若要先设 Goal，再按计划持续执行，先留在 Plan，空闲时用 [Shift+Tab](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tui/src/chatwidget/tests/plan_mode.rs#L1430-L1446) 切回 Default，核对模式和已有目标。支持目标的版本可输入 `/goal 按刚确认的方案修复历史读取。验收时保持实时消息可用，切回会话保留草稿和阅读位置，回归测试通过。` 这条路径只启动一次。单独输入 `/goal` 可查询目标。

上述斜杠命令由 CLI 解释。RC 现有聊天框直接发送文本，不能靠把 `/plan` 当作聊天消息来切换模式。Plan 的[行为指引](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/collaboration-mode-templates/templates/plan.md#L5-L37)允许检查工程，要求避免实施。原有沙箱、审批和文件权限始终有效。

## 手机界面

下面是开发版本在 390 × 844 浏览器视口中的截图。使用合成对话回放隔离测试的方案、目标与步骤，点击图片可查看原图。没有使用真实账号或用户消息。

| 1 · 聊天中切换 Plan | 2 · 会话菜单分区 |
| --- | --- |
| ![输入框右上方切换 Plan 且保留输入内容](images/mobile-plan-flow/composer.png) | ![上方是常用交互，下方是可折叠的会话管理](images/mobile-plan-flow/menu.png) |
| **3 · 核对最新方案** | **4 · 编辑目标并确认开工** |
| ![继续讨论或从方案设置任务目标](images/mobile-plan-flow/proposal.png) | ![编辑验收条件并明确确认创建目标](images/mobile-plan-flow/confirm.png) |
| **5 · 查看和暂停目标** | **6 · 跟踪执行步骤** |
| ![目标已激活，可以编辑、暂停、清除](images/mobile-plan-flow/goal.png) | ![三步完成一步，第二步进行中，可以展开开工时的方案](images/mobile-plan-flow/steps.png) |

### 置顶会话

浅色主题使用浅灰底，深色主题使用蓝灰底。标题前不显示置顶标记，读屏仍可识别置顶状态。置顶区与普通会话区之间只画一条 1 像素细线。切换到目录视图时，分割线排在最后一组置顶目录下方。筛选后只剩一类会话时隐藏分割线。执行、待处理和未读的标识保持原意。

| 浅色主题 | 深色主题 |
| --- | --- |
| ![浅灰色置顶行和分割线](images/mobile-plan-flow/pin-light.png) | ![蓝灰色置顶行和分割线](images/mobile-plan-flow/pin-dark.png) |

### 输入框右上角

在输入框**外侧右上角**放置「Plan 模式」复选框，右端与输入框边框对齐，随输入区固定。沿用「会话勿扰」的复选框样式，图标和文字整块可点。勾选状态直接表示当前会话模式。标题和菜单不再重复放置模式标记或开关。

```text
● Codex 正在处理 5m 56s    ☑ Plan 模式
┌────────────────────────────────────┐
│ 输入消息…                        ↑ │
│                                  ↓ │
│ 粘贴 剪切 附件 提示词    停止 发送 │
└────────────────────────────────────┘
```

左侧优先显示已有的处理、计时或重连信息。空闲且已有提案时显示「查看计划」，直接打开工作计划弹窗。没有提案时左侧留空。开关不占用下方工具栏。高度不超过 400 像素的横屏展开内嵌审批详情时暂时隐藏这行，确保审批按钮可操作。

会话空闲且设置可核对时可切换。切换影响同一会话后续轮次，保留当前输入、附件和阅读位置。原生确认后才更新勾选状态。切换中、运行中和待交互期间暂时禁用。新建会话显示「启用 Plan」时可明确选择 Plan。已有会话无法核实设置时显示「Plan 待核对」或禁用开关。取消勾选只退出 Plan，不发消息、不创建目标、不开始实施。

### 会话菜单

沿用聊天右上角「…」或聊天页左滑打开的会话菜单。弹窗顶部保留会话名称、设备、目录和关闭按钮。下面按用途分成「常用交互」和「会话管理」，同一弹窗内上下排列。会话列表左滑仍为置顶、勿扰、重命名、删除。

常用交互第一行并排放「工作计划」和「任务目标」，第二行「子智能体」占满整行。三个入口各自打开对应弹窗，仅查看内容不会切换模式。

| 会话管理左列 | 会话管理右列 |
| --- | --- |
| 置顶 / 取消置顶 | 重命名 |
| 复制会话 ID | 查找消息 |
| 会话详情 | ☐ 会话勿扰 |

「复制终端恢复命令」在管理区独占一行。最下方用分隔线隔开「永久删除」，保留原有权限、占用检查与确认流程。两区默认展开，管理区可以收起，短屏时可在弹窗内滚动。

### 讨论与开工

| 用户所处阶段 | 手机上的操作 | 操作结果 |
| --- | --- | --- |
| 已有对话，正在构思 | 在输入框右上角勾选 **Plan 模式** | 核验成功后即可在原对话继续讨论，无需打开菜单 |
| 继续讨论 | 在原输入框直接提需求、回答问题、附上文档 | 新提案更新到「工作计划」。取消勾选只退出 Plan，不创建目标或启动开发 |
| 收到方案 | **继续讨论** 或 **设置任务目标** | 前者回到输入框，后者打开目标预览。两者都不发送消息、不启动开发 |
| 确认开工 | 编辑并核对目标 → **按计划创建目标并开始** | 退出 Plan，核验普通模式后创建原生 Goal。无需再点一次「实施」 |
| 正在开发 | 工作计划查看当前步骤，任务目标查看或暂停目标 | 有原生步骤才显示完成数。没有步骤也能查看采用的方案和 Goal 状态 |

### 工作计划

首次勾选 Plan 模式时提示会影响这条会话的其他客户端。已有普通聊天内容可继续使用。空状态提供可以复制的示例「请根据我们刚讨论的方案，列出实施计划、验收条件和需要我决定的事项，等我确认后再实施。」复制会保留原草稿，用户自行发送。

同一账号下，手机和电脑在 RC 中打开同一环境、同一会话时，双方都可以切换。即使没有新消息，另一端也会收到模式变化并核对当前会话。关闭后首次开启的提示会一并消失。切换不会触发聊天记录重载。设备短时离线或页面被系统挂起时，恢复连接或回到前台后再核对。

点击发送后，若核对发现另一端已改变模式，RC 提示「Plan 模式已变化，请核对后再发送。」并尝试还原草稿。若你已输入下一条，保留新输入，原消息留在发送失败的气泡中。服务端也会检查消息排队期间和实际发出前已经观察到的模式变化。被拒绝的消息不会自动重发。

整理新提案时仍可查看上次方案。新提案完整到齐后在同一位置更新。普通回复或澄清问题不会清空方案。截图里的「RC-02」来自示例方案原文，RC 不自动编版号。进入目标设置前请确认方案已包含最新讨论。

### 任务目标

从方案进入时，完整方案会填入可编辑输入框。用户可改写为结果、范围和验收条件。4,000 个字符以内保存在原生目标中。更长的内容最多 30,000 个字符，提交按钮附近会提示确认后把全文保存到目标机的 Codex 附件目录。关闭预览不会创建附件。原方案可展开对照，全程无需额外调用模型生成摘要。也可从「任务目标」单独进入原有手动管理界面。

主按钮明确提示退出 Plan 和可能立即消耗额度。只有完整提案已核对、没有现存目标、会话空闲且具备原生能力时才可使用。返回继续讨论不会更改模式。原生目标已经存在时保留查看、编辑、暂停、恢复和清除。即使目标已完成也不自动替换。

开工后，工作计划优先显示当前步骤，下面可展开「开工时的方案」。目标和方案可互相查看。步骤只统计明确上报的状态，Token 和时间单独展示。目标暂停或清除后，当前轮仍可能继续。此后修订提案不会悄悄改写已生效的目标。

## 接入原生能力

以 Codex CLI 0.180.0 生成的实验协议和[官方 App Server 文档](https://developers.openai.com/codex/app-server/)为基准。部署时仍须按每个目标的实际能力判断。Web 接口见[架构说明](architecture-overview.md#子智能体任务目标与工作计划)和 [v2 契约](api-v2.json)。

### 切换和同步

- **检测能力**。沿用[现有 RPC 初始化](../backend/codex_rc/rpc.py)，在同一已授权目标和连接代次内按需查询 `collaborationMode/list`。需要同时支持 `plan` 和 `default`。预设列表只能说明可选模式。[接入会话的响应](../backend/codex_rc/sessions.py)可读取 [`thread/resume.collaborationMode`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L532-L541)。本版 `thread/start` 和 `thread/read` 都未返回该字段。对刚由 RC 创建且能核对模型和推理强度的会话，允许用户第一次明确选择 Plan。来源不明的旧会话不沿用此例外。
- **只切换设置**。复用[设置写入前的检查](../backend/codex_rc/usage.py)，在 Web API 中只接受枚举选择。服务端以当前已核验的模型和推理强度构造 [`thread/settings/update.collaborationMode`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L313-L319)。模式设置的 `developer_instructions` 用 `null` 选择内置模板，不从浏览器接收原始指令。保持权限、审批、沙箱和其他设置不变。已接入的会话只接受空指令或与已核验的 0.180.0 内置模板一致的指令。遇到其他非空模板时禁止覆盖。
- **核对生效**。更新成功的响应可为空。监听 [`thread/settings/updated`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L365-L390) 中的 `params.threadSettings.collaborationMode.mode`。按会话和事件顺序处理通知先于响应、其他客户端切换和重新接入。缺少可靠依据就保持待核对，禁止猜测开工。客户端只需模式、能力和操作状态。不会为查模式而自动恢复未加载历史。
- **继续使用现有发送链路**。用户随后在聊天框自然输入，[正常发送](../backend/codex_rc/session_commands.py)沿用 `turn/start`。无须每次重传整段聊天或重置模式。`turn/steer` 不能切换模式，正在运行时保留原补充指令行为。关闭弹窗、返回列表、网页刷新都不主动切换。

### 方案、步骤和目标分别核对

| 展示 | 数据来源 | 规则 |
| --- | --- | --- |
| 讨论方案 | `item/plan/delta` 和 `item/completed` 中类型为 `plan` 的最终项 | 按会话、轮次、原生条目标识合并。最终正文校正增量。只在完整内容改变时更新版本。未经核验的聊天文字或截断项不能作为启动依据 |
| 执行步骤 | `turn/plan/updated` 中的步骤和状态 | 沿用[步骤校验](../backend/codex_rc/domain.py)。同轮最新快照替换旧快照。新轮开始时将上一份标记为「上次步骤」，避免混入本轮。无数据时显示「尚未收到执行步骤」 |
| 任务目标 | `thread/goal/get`、已核验的目标写入结果和原生通知 | 以原生状态为准，区分激活、暂停、受阻、额度受限、预算受限和完成。步骤全勾选也不自动结束目标 |

0.180.0 的 [Plan 模式拒绝调用 `update_plan`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/core/src/tools/handlers/plan.rs#L86-L96)。普通模式下该工具的[开关解析](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/core/src/config/mod.rs#L3008-L3014)和[工具注册](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/core/src/tools/spec_plan.rs#L1610-L1618)也独立于 Plan 模式。即使启用，是否上报步骤仍取决于执行时的实际调用。RC 不改用户配置，也不能凭没收到事件就判断工具未开启。

### 用户一次确认，后台分步核验

1. 在同一会话的操作顺序中复核身份、目标授权、代次、接入状态、空闲状态、待交互、未决写入、模式、提案版本和目标是否存在。若方案已变化，请用户核对新版。
2. 已在普通模式时跳过切换。在 Plan 模式时先切回 Default，确认原生设置生效，再复核上述前置条件。另一端在此期间改过设置、开始任务或另设目标时停止操作。
3. 复用[原生目标管理](../backend/codex_rc/workspaces.py)及[现有校验](../backend/codex_rc/server/controls.py)，以确认过的目标正文或已验证的附件引用调用一次 `thread/goal/set`。不另发「开始实施」。[目标参数](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L971-L988)没有 `planId`，应把关键验收条件写进目标文本。原生目标激活后[可能立即启动轮次](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/thread_goal_processor.rs#L149-L160)。
4. 分别记录模式切换和创建目标的进展。目标核实后显示「目标已激活」，收到运行事件再显示「正在执行」。跨客户端没有原子条件创建保证。发现不一致时展示原生现状并让用户核对，禁止自动覆盖、回滚或补发。

### 长目标附件

| 确认前核对 4,846 个字符的目标 | 保存后按需展开全文 |
| --- | --- |
| ![目标全文保存提示和按计划创建目标按钮](images/mobile-plan-flow/long-goal-confirm.png) | ![已激活的附件目标和展开完整目标按钮](images/mobile-plan-flow/long-goal-view.png) |

[Codex 终端的长目标处理](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tui/src/goal_files.rs#L97-L160)把目标正文单独保存，原生 Goal 使用固定的读文件指令。RC 沿用这个目录和引用格式。在目标机的 `CODEX_HOME/attachments/<UUID>/goal-objective.md` 中保存本次确认的全文。RC 的上限与完整方案预览一致。字数按去掉首尾空白后的 Unicode 码点计算。

1. 接到确认后，核对当前会话与原生目标。原生文件接口在目标机创建独立目录，写入 UTF-8 文本并读回比对。核对失败即停止。原生模式切换和目标创建是两个独立操作，退出 Plan 后写入失败不会自动切回。
2. 保存后再次核对目标版本，按计划开工还会重新检查会话是否空闲、模式和方案是否有效。出现冲突时保留已有目标，不自动重发。每次编辑长目标使用新文件，失败或清除目标后不自动删除文件。
3. 只为当前授权账号、设备环境和会话展开 RC 已确认的附件。由其他终端创建、路径异常、内容已被更改或无法核验的附件不会展示正文。此时可暂停或清除目标。稳定的原生账号可跨 RC 登录设备和重连核对。未登录或 API Key 下的授权回执只在原连接代次有效。

[文件与回执校验细节](architecture-overview.md#子智能体任务目标与工作计划)包括同机并发修改的限制。

### 数据范围与恢复

在 RC 进程内为已授权且已接入的会话保留有界快照，按 Web 所有者、工作区、目标、原生账号、连接代次和会话隔离。保留最新提案、确认开工时采用的提案和最近步骤。提案预览上限为 30,000 字符，截断后只读。复用已选会话的事件订阅和[有限历史分页](../backend/codex_rc/history_loading.py)，合并重复通知。关闭弹窗后不为工作计划轮询全部会话。

刷新或重连后先恢复原生状态，再从授权历史窗口内读取最近的完整提案。不额外全量扫描。找不到时提示「当前历史范围内没有完整方案」，可按需上翻。目标编辑、清除或连接换代后，不能再核实关联时隐藏「开工时的方案」，原生目标仍按实际状态查询。浏览器回执只保存操作定位信息，不保存提案、指令和目标正文。

## 中断和多端操作

| 场景 | 反馈与处理 |
| --- | --- |
| 版本不支持、读取不到有效模型或无法确认模式 | 明确说明能力限制，仍可查看方案或在原终端处理。不得伪造切换成功 |
| 正在运行、待审批、等待回答或已有活跃 Goal | 保留查看入口，先处理已有交互。切换前让用户自行处理活跃目标。不得自动中断或暂停 |
| 模式已切回但创建目标失败 | 提示「已退出 Plan，目标创建失败」，保留目标草稿。允许用户核对后重新创建或自行返回 Plan |
| 网络断开、双击或其他设备同时操作 | 提交中禁止重复动作。按原操作 ID 查结果。响应未知时先核验原生状态，不能自动重发或把超时当作失败 |
| 没有目标接口 | 保留讨论、查看提案和手动退出。也可在普通模式由用户自行发送实施要求，不承诺持续目标跟踪 |
| 用户切换会话、账号或失去授权 | 清除旧弹窗内容，停止旧请求。晚到的结果只归属原会话，防止在其他会话触发下一步 |

## 如何处理附件和快捷指令

第一版沿用聊天中的「＋附件」。进入 Plan 后可将支持的文本附件和要求一起发送，或在对话中告诉 Codex 授权工程内的相对路径。例句为「请结合 `docs/design.md` 和我们刚才的讨论，更新方案并列出仍需确认的事项」。方案由 Codex 阅读材料后提出。打开计划弹窗不会发送未提交的文件。

后续若确需在弹窗内选文件，可提供「本机附件」和「工程文件」，选择后先回到草稿核对。工程文件只展示当前授权目录内的结果和相对路径，发送前复核设备、会话、目录、文件归属与边界。无需提供代码编辑器。原生 [`thread/prepareApprovedPlan`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L1993-L2018)面向新会话首轮，不适用于给当前会话导入文档。

此前讨论的两条快捷提示词留作备选。普通模式下可以请 Codex「根据前面的讨论整理步骤和验收条件，等我确认后再实施」。明确要开工时也可请它「用刚确认的方案创建原生任务目标，若有未结束目标请先询问」。这种方式依赖模型实际调用[可用的目标工具](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tools/src/goal_spec.rs#L37-L60)，工具也可能替换已完成的目标。首版优先使用原生模式和直接创建目标，避免重复发送、误开工和覆盖。

## Gateway 可借鉴的实现

按 [Gateway fa1cd2b](https://github.com/yunhaoli24/codex-gateway/tree/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2) 源码核对，未运行其服务。RC 借鉴了主动写入所选模式、同步原生状态以及分开展示方案与步骤的做法。为支持 Goal 持续跟踪，开工动作采用一次明确的原生目标创建。

- [模式选择](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/composables/composer/useComposerTurnSubmit.ts#L153-L165)复用当前模型、推理强度并保存会话设置。Gateway 的注释明确提到，只保存在页面的标志可能和恢复后的会话状态不一致。
- [方案正文](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/thread/items/planning/PlanItem.vue#L15-L24)与[执行步骤](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/thread/items/planning/TurnPlanItem.vue#L17-L52)分开渲染。Gateway 将同一轮的[计划更新合并到同一条记录](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/shared/thread-history/canonical-events.ts#L39-L46)，从已载入历史[倒序找最近一份计划](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/utils/thread-plan.ts#L6-L27)。
- [继续讨论与开始实施](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/thread/items/planning/PlanImplementationActions.vue#L46-L86)的效果不同。继续讨论会隐藏该项确认提示。实施会先保存默认协作模式，再发送一条普通指令。[目标写入](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/runtime/thread-goals.ts#L12-L31)是独立操作。在所核对的路径中，没有发现把任意文档直接导入已有会话计划，或自动绑定 Plan 和 Goal 的功能。
- 工程文件使用 [@ 搜索与插入](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/components/chat/composer/editor/useFileMentions.ts#L75-L114)。[发送前核验](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/server/utils/gateway/project-files/project-file-references.ts#L9-L68)依据服务端会话的工程目录。本机的[附件上传](https://github.com/yunhaoli24/codex-gateway/blob/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2/app/composables/composer/useAttachmentUpload.ts#L43-L76)另走上传链路。手机可保留这种区分，改用点选操作。

## 隔离验证

2026-12-26，Linux 上使用已安装的 Codex 0.180.0、临时 HOME 和 CODEX_HOME、独立 App Server、回环 SSH StreamLocal、CLI 代理及两个协议客户端。仅操作一次性合成会话。切换测试不提交轮次。讨论与执行测试由本机回环模拟模型按顺序返回固定事件，未使用真实用户凭据或真实模型。测试中的 Goal 能力显式开启。

| 验证内容 | 观察结果 |
| --- | --- |
| 两端接入同一会话，SSH 客户端切至 Plan，代理端切回 Default | 两次响应均为空对象，两个已接入客户端都收到设置通知。重读模式一致。切换没有触发新轮次，模型、推理强度、沙箱和审批策略未变 |
| 新建空会话后立即由第二端接入 | 尚未产生可恢复历史时，第二端接入失败。补入合成历史后可接入。未接入的客户端不能依赖设置通知 |
| Plan 下连续两轮普通发送，分别返回两份合成提案 | 两次请求均带原生 Plan 指引，第二次包含上一版。每端每轮收到提案增量和一份完成项，没有步骤通知。RC 现有分页加载函数取回两轮提案 |
| 切回普通模式后，只创建一次原生 Goal | 两端各收到同一次启动事件，执行请求带有第二版提案和后续普通模式指引。另一端暂停后读回 `paused`。没有额外提交实施指令 |
| 双端讨论后使用第二版 5,619 字符的方案，通过 RC HTTP 接口确认并重提相同操作 ID | 原生 Goal 采用标准文件引用，附件只有一份，RC 读回全文且关联正确。两个客户端各观察到同一轮启动、三个步骤，另一端暂停后读回 `paused`。接入使用合成身份和测试绑定，模型请求只到本机回环夹具 |
| 暂停状态验证直接目标和附件 | 中文、emoji、组合序列在 4,000 码点时直接设置成功，再加一字原生拒绝。4,001 个汉字和 30,000 个 emoji 通过原生附件写入、读回及引用核验，未启动轮次 |
| 对照试验，在执行轮模拟调用 `update_plan` | 未配置该工具时，原生服务报告不支持，两个客户端均无步骤事件。仅在临时配置中启用 `tools.update_plan.enabled` 后，两端均收到一次步骤更新，分别包含一项已完成和一项进行中 |

开发完成后复测 RC 的原生读写链路。新建会话首次切入 Plan，连续两次修订方案，第二个客户端接入后读到 Plan。RC 退出 Plan 并按第二版提案创建目标。两端各观察到同一次执行启动、三项步骤中的一项已完成、一项进行中、一项待开始。另一端暂停目标后读回 `paused`。两次讨论和一次执行均使用回环模拟模型。

### 两个浏览器同步开关

2026-12-26 使用独立 Codex 0.180.0、一次性目录和回环 SSH，两个浏览器通过临时 HTTPS 与 WSS 服务登录同一合成账号。WebKit 手机视口与 Chromium 桌面视口共用 RC 已接入的同一个新建空会话。两端轮流开关，临时延迟常规目录响应，检查各自的草稿和原生操作次数。

| 场景 | 手机开启 | 电脑关闭 | 电脑开启 | 手机关闭 |
| --- | ---: | ---: | ---: | ---: |
| 两端均在线 | 561 ms | 491 ms | 562 ms | 616 ms |
| 点击前先断开另一端的 WSS | 2,181 ms | 2,204 ms | 2,675 ms | 2,722 ms |

表中是单次从点击到两端开关状态一致且可操作的时间，含浏览器操作和检查开销。每组恰好四次设置写入，零次对话启动。在线组没有读取聊天历史。断线组发生一次历史补读。未使用真实服务账号、实体手机或公网连接，不能据此推算生产延迟。

另一次在浏览器完成预检后暂缓手机的消息请求。电脑关闭 Plan，手机编辑下一条草稿后才放行旧请求。RC 返回拒绝回执，旧消息留在失败气泡，新草稿保留。两端均显示已退出 Plan，原生会话仍为零轮。

### 输入区排版试验

2026-12-26 在 WebKit 和 Chromium 中使用合成会话，临时在输入框上沿插入 44 像素高的状态行。在 320 至 430 像素宽度下分别检查空闲、处理和重连文案，覆盖长短草稿，并用缩小的可视区域模拟键盘弹出。历史箭头和发送工具栏保持原位。空闲时增加这一行会减少约 44 像素的可见对话高度。此项仅验证排版，尚未接入模式控制或进行手机真机测试。

### 开发版本验收

使用模拟 HTTP 和原生协议测试核对连接代次、模式通知先后顺序、权限、空闲状态、旧方案、目标冲突、回执不明及重复提交。浏览器回归覆盖手动开关、继续讨论、目标预览、开工、步骤更新、关闭弹窗和保留输入。实现及测试见[前端实施记录](frontend-unification-progress.md)。

尚未在实体手机、生产部署或真实模型上验证这条工作流。其他版本的模板和工具可用性需要分别核实。短会话中能看到旧方案也不能证明上下文压缩后一定保留。此前的[方案示意图](images/mobile-plan-proposal/plan.svg)和[目标示意图](images/mobile-plan-proposal/goal.svg)只作设计记录。
