# 从讨论到开发的手机工作流

2026-12-26 · **设计评审稿**。当前版本已有[工作步骤和目标管理](user-guide.md#任务进度)。本文提出的模式切换、方案预览和从方案创建目标均尚未上线。

**建议让 RC 直接切换 Codex 的原生 Plan 模式。** 在同一条会话里讨论和修改方案，满意后核对任务目标，确认开工。Codex 负责提问、形成方案、开发和上报进度。RC 负责展示、核验状态和转达用户选择。手机上可以省掉生成、更新、导入计划的多组按钮。

[终端用法](#终端里怎样用) · [手机界面](#手机界面) · [原生接口](#接入原生能力) · [异常处理](#中断和多端操作) · [Gateway 对照](#gateway-可借鉴的实现) · [隔离验证](#隔离验证)

## 终端里怎样用

1. 在当前 Codex CLI 会话空闲时输入 `/plan`，也可以带上第一句话，例如 `/plan 根据刚才的讨论，为大历史会话设计加载方案，先核实项目现状，再和我确认范围。` [官方命令说明](https://developers.openai.com/codex/cli/slash-commands/)
2. 直接对话。Codex 可以查看工程、调查现状、询问取舍，信息足够后给出方案。用户可以说「把手机切回后保留草稿和阅读位置也加进去」。[原生模板](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/collaboration-mode-templates/templates/plan.md#L124-L128)要求修订时给出完整替代方案。需求还不清楚时，可能先提问。进入模式本身不会替用户提出任务。
3. 出现实施选择时，想再改就选留在 Plan。想直接开发就选在原会话实施。Codex CLI 0.180.0 会切回普通模式并发送实施指令。另一个清空上下文后实施的选项会开新会话。[原生实施选项](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tui/src/chatwidget/plan_implementation.rs#L9-L92)
4. 若要先设 Goal，再按计划持续执行，先留在 Plan，空闲时用 [Shift+Tab](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/tui/src/chatwidget/tests/plan_mode.rs#L1430-L1446) 切回 Default，核对模式和已有目标。支持目标的版本可输入 `/goal 按刚确认的方案修复历史读取。验收时保持实时消息可用，切回会话保留草稿和阅读位置，回归测试通过。` 这条路径只启动一次。单独输入 `/goal` 可查询目标。

上述斜杠命令由 CLI 解释。RC 现有聊天框直接发送文本，不能靠把 `/plan` 当作聊天消息来切换模式。Plan 的[行为指引](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/collaboration-mode-templates/templates/plan.md#L5-L37)允许检查工程，要求避免实施。原有沙箱、审批和文件权限始终有效。

## 手机界面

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

左侧优先显示已有的处理、计时或重连信息。空闲且已有完整提案时，建议显示「查看计划」，直接打开同一个工作计划弹窗。没有提案时左侧留空。无论是否输入文字，开关都不遮挡草稿或上下箭头，也不挤占下方工具栏。附件预览和交互提示不得覆盖开关。

空闲时可直接切换。切换仅影响同一会话后续轮次，保留当前输入、附件和阅读位置。以原生确认结果更新勾选状态。切换中防止重复操作，运行中保留原状态并暂时禁用，当前轮结束后再允许切换。状态未知时显示「待核对」，不能画成已关闭。取消勾选只退出 Plan，不发送消息、不创建目标、不开始实施。

### 会话菜单

沿用聊天右上角「…」或聊天页左滑打开的会话菜单。弹窗顶部保留会话名称、设备、目录和关闭按钮。下面按用途分成「常用交互」和「会话管理」，同一弹窗内上下排列。会话列表左滑仍为置顶、勿扰、重命名、删除。

常用交互第一行并排放「工作计划」和「任务目标」，第二行「子智能体」占满整行。三个入口各自打开对应弹窗，仅查看内容不会切换模式。

| 会话管理左列 | 会话管理右列 |
| --- | --- |
| 置顶 / 取消置顶 | 重命名 |
| 复制会话 ID | 查找消息 |
| 会话详情 | ☐ 会话勿扰 |

「复制终端恢复命令」在管理区独占一行。最下方用分隔线隔开「永久删除」，保留原有权限、占用检查与确认流程。建议默认展开两区，让常用操作和原有管理入口都能直接点击。管理区可以收起，短屏或键盘可见时优先保证常用交互可见，允许菜单内容在弹窗内滚动。

### 讨论与开工

| 用户所处阶段 | 手机上的操作 | 操作结果 |
| --- | --- | --- |
| 已有对话，正在构思 | 在输入框右上角勾选 **Plan 模式** | 核验成功后即可在原对话继续讨论，无需打开菜单 |
| 继续讨论 | 在原输入框直接提需求、回答问题、附上文档 | 新提案更新到「工作计划」。取消勾选只退出 Plan，不创建目标或启动开发 |
| 收到方案 | **继续讨论** 或 **设置任务目标** | 前者回到输入框，后者打开目标预览。两者都不发送消息、不启动开发 |
| 确认开工 | 编辑并核对目标 → **按计划创建目标并开始** | 退出 Plan，核验普通模式后创建原生 Goal。无需再点一次「实施」 |
| 正在开发 | 工作计划查看当前步骤，任务目标查看或暂停目标 | 有原生步骤才显示完成数。没有步骤也能查看采用的方案和 Goal 状态 |

### 工作计划

![原生 Plan 模式收到第二版方案，可继续讨论或进入目标设置](images/mobile-plan-proposal/plan.svg)

首次进入时只需说明「先和 Codex 讨论，确认方案后再开始开发」。首次勾选 Plan 模式时提示会影响这条会话的其他客户端。已有普通聊天内容可继续使用。进入后可给一条输入示例「根据我们刚讨论的方案，列出实施步骤、验收条件和需要我决定的事项」，只作提示，保留原草稿。

新提案生成时显示「整理中」，完成前仍可查看上次方案。新提案完整到齐后在同一位置更新。只有能核验前后版本和变更项时才显示「第 2 版」「本次新增」。原文没有小节时直接显示原文。普通回复或澄清问题不会清空方案，也不显示虚构的进度。讨论改变了范围但尚无新提案时，提醒用户先核对目前采用的内容。

### 任务目标

![核对采用的提案、目标及完成条件，确认后退出 Plan 并创建目标](images/mobile-plan-proposal/goal.svg)

从方案进入，先展示来源和目标全文。首版允许把完整的短方案带到可编辑输入框，用户可改写为结果、范围和验收条件。没有明确验收条件就提示补充。超过现有 4,000 字符限制时保留原方案供对照，请用户精简目标，禁止静默截断。无需额外调用模型生成摘要。也可从「任务目标」单独进入原有手动管理界面。

主按钮明确提示退出 Plan 和可能立即消耗额度。只有完整提案已核对、没有现存目标、会话空闲且具备原生能力时才可使用。返回继续讨论不会更改模式。原生目标已经存在时保留查看、编辑、暂停、恢复和清除。即使目标已完成也不自动替换。

开工后，工作计划优先显示当前步骤，下面可展开「开工时的方案」。目标和方案可互相查看。步骤只统计明确上报的状态，Token 和时间单独展示。目标暂停或清除后，当前轮仍可能继续。此后修订提案不会悄悄改写已生效的目标。

## 接入原生能力

以本机 Codex CLI 0.180.0 生成的实验协议和[官方 App Server 文档](https://developers.openai.com/codex/app-server/)为基准。下列内容描述建议的改动，部署时仍须按每个目标的实际能力判断。

### 切换和同步

- **检测能力**。沿用[现有 RPC 初始化](../backend/codex_rc/rpc.py)，在同一已授权目标和连接代次内按需查询 `collaborationMode/list`。需要同时支持 `plan` 和 `default`。预设列表只能说明可选模式。原有[接入会话的响应](../backend/codex_rc/sessions.py)可读取 [`thread/resume.collaborationMode`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L532-L541)。本版 `thread/start` 和 `thread/read` 均未返回该字段。未核实前显示「模式待确认」，不能因缺字段推断普通模式。
- **只切换设置**。复用[设置写入前的检查](../backend/codex_rc/usage.py)，在 Web API 中只接受枚举选择。服务端以当前已核验的模型和推理强度构造 [`thread/settings/update.collaborationMode`](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L313-L319)。模式设置的 `developer_instructions` 用 `null` 选择内置模板，不从浏览器接收原始指令。保持权限、审批、沙箱和其他设置不变。若有自定义模式指令且无法保证保留，先禁止切换。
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
3. 复用[原生目标管理](../backend/codex_rc/workspaces.py)及[现有校验](../backend/codex_rc/server/controls.py)，用用户核对的完整目标调用一次 `thread/goal/set`。不另发「开始实施」。[目标参数](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server-protocol/src/protocol/v2/thread.rs#L971-L988)没有 `planId`，应把关键验收条件写进目标文本。原生目标激活后[可能立即启动轮次](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/app-server/src/request_processors/thread_goal_processor.rs#L149-L160)。
4. 分别记录模式切换和创建目标的进展。目标核实后显示「目标已激活」，收到运行事件再显示「正在执行」。跨客户端没有原子条件创建保证。发现不一致时展示原生现状并让用户核对，禁止自动覆盖、回滚或补发。

### 数据范围与恢复

在 RC 进程内为已授权且已接入的会话保留有界快照，按 Web 所有者、工作区、目标、原生账号、连接代次和会话隔离。只保留最新提案、确认开工时采用的提案和最近步骤。临时版号只在有连续依据时显示。复用已选会话的事件订阅和[有限历史分页](../backend/codex_rc/history_loading.py)，合并重复通知。关闭弹窗后不轮询全部会话。

刷新或重连后先恢复原生状态，再从授权历史窗口内读取最近的完整提案。不额外全量扫描。找不到时提示「当前历史范围内没有完整方案」，可按需上翻。来源关联丢失时保留目标全文，将采用的方案标为「待核对」。不把原生指令、提案或目标正文放入审计日志、浏览器持久存储或项目文件。

## 中断和多端操作

| 场景 | 建议反馈与处理 |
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

按 [Gateway fa1cd2b](https://github.com/yunhaoli24/codex-gateway/tree/fa1cd2b66c8f7e55a93a5bfac9b7beeb6de5c6c2) 源码核对，未运行其服务。建议借鉴模式同步与方案展示。RC 用户希望借助 Goal 持续跟踪，所以将开工动作设计为确认目标后启动。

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
| 对照试验，在执行轮模拟调用 `update_plan` | 未配置该工具时，原生服务报告不支持，两个客户端均无步骤事件。仅在临时配置中启用 `tools.update_plan.enabled` 后，两端均收到一次步骤更新，分别包含一项已完成和一项进行中 |

验证覆盖原生协议和 RC 的读取路径。尚未验证手机交互、原终端界面渲染、真实模型何时输出方案、其他版本及生产环境。不能把短会话中能看到旧方案推广为上下文压缩后一定保留，也不能据此判断特定用户的设备配置。

### 输入区排版试验

2026-12-26 在 WebKit 和 Chromium 中使用合成会话，临时在输入框上沿插入 44 像素高的状态行。在 320 至 430 像素宽度下分别检查空闲、处理和重连文案，覆盖长短草稿，并用缩小的可视区域模拟键盘弹出。历史箭头和发送工具栏保持原位。空闲时增加这一行会减少约 44 像素的可见对话高度。此项仅验证排版，尚未接入模式控制或进行手机真机测试。

### 开发后的验收顺序

1. 先在模拟后端验证模式同步、通知乱序、旧版本降级、用户切换与撤权、正在运行及待交互时的限制。同步更新 Web 契约、生成类型及测试。
2. 用手机视口验证空状态、提案修订、普通回复不清空、返回保留草稿和阅读位置。大历史会话限制读取量，进入和退出不应触发额外轮次或整段历史刷新。
3. 隔离双端验证二次点击、异端先改目标、切换成功但创建失败、断线后结果未知。只有用户确认的目标可启动，不能重复提交。
4. 最后在用户专门授权的测试会话验证实际讨论、目标启动和步骤跟踪，分别记录有无步骤工具的行为。
