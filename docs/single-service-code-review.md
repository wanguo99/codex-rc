# Codex RC 单一服务代码审查与清理清单

[实施与验证](single-service-implementation.md) · [文档索引](index.md) · [当前重构计划](maintenance-refactor-plan.md) · [架构参考](architecture-overview.md) · [数据一致性](data-consistency-audit.md)

审查日期为 2026-12-26（北京时间），基线为 [fff3c09](https://github.com/wanguo99/codex-rc/tree/fff3c09825e0d61ad4d934d10a178037b105a3cd)。以下行号、统计与复现结果均对应这个提交。本次交付审查记录和合成场景截图，未修改业务实现、运行配置、数据或部署。下文的优先级和处理方案是审查建议。

[Local 残留](#local-和-combined-残留) · [Central 去名](#central-去名清单) · [接口与文档](#前后端契约与运维文档) · [数据一致性](#数据一致性与交互正确性) · [UI 与 UX](#工作台-ui-与-ux) · [代码与架构](#代码质量和架构) · [验证记录](#验证记录) · [建议执行顺序](#建议执行顺序)

## 结论与优先级

**可以按单一服务规划下一版。** 在启动入口、运行时装配、HTTP 路由和目标连接路径中，未发现仍可启动的独立 Local、combined、v1 服务或 RC 直连本机 Codex Socket 的入口。还有可以执行的旧辅助脚本、只被测试调用的路径、失去调用者的类型和分支，以及仍向外声明两种模式的契约。用户界面可以先统一使用 **Codex RC**。删除 API 字段、调整外部地址和改变磁盘格式应分别评估。

**最先处理写入与状态一致性。** 旧连接代次会让一次确定未发送的消息长期处于待核对状态。跨设备更新会静默覆盖其他会话的弹窗设置。清理偏好失败会中断原生消息读取。三项均有隔离复现，分别见 D1、D2、D3。

| 建议优先级 | 应先解决的问题 | 可观察的完成条件 |
| --- | --- | --- |
| P1 数据与操作 | D1 写入回执、D2 设置覆盖、D3 删除事件、D4 受限回执、D5 发送意图 | 确定拒绝可继续输入，结果未知不重发，跨设备设置不丢，原生事件不中断，用户清楚消息将送往哪一轮 |
| P1 交互 | U1 键盘焦点、U2 终端遮挡 | 选项始终可见，顶层对话框可操作，切换浮层不向终端发送输入 |
| P2 契约与质量 | D6–D8 阅读位置、容量、增量，C1–C3 契约，U3–U5 可访问性与操作入口，Q1–Q3 维护成本和测试 | 契约与路由一致，冲突可核对，测试能覆盖用户实际路径 |
| 可并行清理 | L1–L6 旧实现、N1 产品文案 | 无额外生成的旧凭据，当前页面不要求用户理解模式，历史拒绝测试仍通过 |
| 分阶段变更 | N2–N5 内部命名、地址、配置、持久化 | 新安装与既有部署均能定位预期状态，旧备份可检验，发布探测与回退有证据 |

证据分为**源码核对**、**隔离复现**和**设计风险**。隔离复现使用合成数据、临时数据库、模拟原生服务或 Chromium，具体范围随项注明。测试通过只覆盖相应断言。下文只列业务影响明确的发现，不用关键词命中次数推断缺陷数。

## 项目功能与运行边界

| 工作流 | 当前实现与应保留的边界 |
| --- | --- |
| 登录、设备和连接 | 独立 Web 用户进入个人工作区，按目标授权连接 Linux 或 Windows。本机同样经 SSH，管理员身份不自动授予目标权限。浏览器登录、SSH 身份和 Codex 账户各有作用域。 |
| 会话工作台 | 优先发现已加载会话，历史和归档分页展示。支持监控、搜索、按需恢复、经核验的目录创建会话、命名与生命周期操作。保留原始 threadId，同名 ID 按目标和连接代次隔离。 |
| 实时与交互 | 浏览器通过 HTTP 读取快照与提交操作，WSS 推送变更和选中会话增量。普通新消息、运行中追加、审批和结构化问题各有流程。[待处理中心](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L2331)已存在，待办和消息已读应继续独立。 |
| 个人和运维 | 设置、阅读位置、通知、账户额度、操作核对、备份、诊断和更新。交互式 SSH 终端默认关闭，显式打开后独立连接。RC 复用原生后台，浏览器退出不应结束原终端的会话。 |

与退役前版本对照，`e00502d` 移除旧浏览器工作台、切换链接和 v1 客户端，`a1bcf93` 移除后端旧入口，`c72f380` 清除旧队列契约，`ccf3722` 移除本机直连。实际边界可从以下三处核实。

- [启动解析](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/mode.py#L11)在无配置时使用唯一服务，显式 `local`、`combined` 被拒绝。[配置读取](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/config.py#L158)仍拒绝旧直连参数。当前默认回环端口为 6202，检出的 6201 示例、历史值和反例不能证明还存在第二个监听器。
- [运行环境读取](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/repository.py#L746)限制为 SSH。[Linux 传输](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/ssh_connector.py#L295)中的 `socketpair` 用作桥接，固定目标 Socket 经认证 SSH 通道打开。不能据此删除 Unix Socket 相关代码。
- [SSH 专项测试](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_central_ssh_only.py#L86)覆盖旧目标拒绝和旧接口不可用。[契约检查](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/check-api-compat.py#L217)防止已退役的接口重新出现。这两类负面测试应保留。

## Local 和 combined 残留

### L1 开发初始化仍生成过时的访问令牌

[安装指南](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/getting-started.md#L97)仍调用 [init-dev-config.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/init-dev-config.py#L21)。第 26–30 行在文件不存在时创建 `access-token`，第 71 行输出文件位置。当前后端没有读取这个文件的认证入口。脚本自己的默认目录还比现行默认私有目录少一层，指南示例通过显式传参避开了差异。

建议将脚本收敛到开发 TLS 证书生成，明确配置目录，保留已有证书对保护。用空目录验证只新建证书与私钥，再用有旧令牌的目录验证脚本不覆盖、不删除已有文件。同步清理 [配置夹具](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_config_file.py#L161)中与测试断言无关的旧令牌准备。

[LAN 测试](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_lan.py#L25)仍准备 6201、旧令牌和 `CODEX_RC_CONFIG_DIR`。可在[已有证书测试](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_lan.py#L180)中补充上述断言。退役前 `CODEX_RC_CONFIG_DIR` 用于旧 Local 目录，不能将它直接用作现行 `CODEX_RC_CENTRAL_DIR` 的替代名。

### L2 已无调用者的配置分支和响应类型

- [config_file.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/config_file.py#L75) 中 `paths` 与 `auth` 仍处理多路径和旧认证方式。现有 `COMMON | CENTRAL` 无对应字段。可移除这两种编码，保留 `path`、`list` 和未知配置拒绝。
- [http_contract.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/http_contract.py#L13) 仍描述两份 OpenAPI，含无引用的 `UnknownReplay`、未注册的 `/auth/pair` 和 `/auth/ssh` 公共路径声明。移除无效声明，保留仍在使用的结果未知与核对语义。
- 对 [共享 schemas.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/schemas.py#L49) 做定义、导入和依赖追踪后，以下 13 个类未发现从现行服务、脚本或测试到达的使用路径。旧类之间的继承不构成外部使用。建议分批移除后比对导出的 v2 契约。

| 基线行号 | 候选类型 |
| --- | --- |
| 49、88 | `StateResponse`、`ThreadDetail` |
| 141–160 | `OperationResponse`、`WorkspaceView`、`WorkspaceCatalog`、`ResumeResponse` |
| 179–216 | `SessionResponse`、`PairingResponse`、`OperationStatus`、`HealthResponse`、`DiagnosticsResponse`、`CapabilitiesResponse` |
| 263 | `InteractionsResponse` |

必须区分 [v2 同名 WorkspaceView](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/schemas.py#L53)。共享文件的 `ThreadSummary`、`SavedPage`、`TranscriptPage` 等仍有调用者，不能整文件删除。

### L3 原来协调双入口提交的代码已不再启用

退役前 `3de0629` 的 `combined.py` 曾安装 [SharedInteractionClaims](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/interaction_claims.py#L141)。当前 [连接运行时](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/runtime.py#L125) 的 `interaction_claims` 和 [SessionManager](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/sessions.py#L114) 的 `claim_interaction` 只初始化为 `None`。消费端仍在 [operation_execution.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_execution.py#L206) 与 [session_commands.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/session_commands.py#L226) 第 226、328 行。

可删掉未装配的类、字段和条件调用。保留 `context_version`、`verify_interaction`、发送前复核、操作日志的派发记录及 SSH 目标归属认领。以两个客户端同时回答、原终端先处理、请求内容变化、回执丢失为回归场景。旧库的认领记录见 N5。

### L4 旧的目录、历史和连接生命周期仍由测试维持

| 位置 | 判断与处理 |
| --- | --- |
| [workspaces.py 第 28–102 行](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/workspaces.py#L28) | `configured`、`catalog()`、`start()` 会在 RC 所在机器解析并判断目录，目前主要由 [test_extensions.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_extensions.py#L45) 直接调用。生产创建使用 [start_remote](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_execution.py#L282)。迁移测试后清理旧路径，保留 SFTP、原生目录核验、`_start_blank`、子代理和目标查询。 |
| [session_history.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/session_history.py#L60)、[domain.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/domain.py#L967) | `turns_page`、`ThreadState.detail()` 只找到测试使用，`earlier_items` 未发现消费端。`saved_threads(catalog=False)` 旧分支也应核实迁移。生产 [catalog.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/catalog.py#L218) 走目录投影。先覆盖历史分页、正文和执行记录再删。 |
| [sessions.py 第 650–727 行](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/sessions.py#L650) | `_new_rpc` 和自主 `run()` 重连循环保留测试路径。实际目标由 [runtime.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/runtime.py#L294) 创建并管理。建议把测试迁至同一入口，保留账户变更触发失效、`manager.state()` 及现行 SSH 退避策略。 |

字段级还可核对 [recent_turns 和 history_truncated](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/domain.py#L934)，以及 [usage_revision](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/sessions.py#L108)。后者仅通过旧 `state().usageRevision` 输出，v2 [目标事件](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/events.py#L107)使用独立修订信息。删除旧投影时保留额度更新触发的通知、仍在使用的修订号和会话允许列表检查。

### L5 前端保留了旧适配器分支

| 位置 | 残留与建议 |
| --- | --- |
| [session.ts](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/domain/session.ts#L104)、[sessionGroups.ts](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/sessionGroups.ts#L48)、[transcript.ts](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/transcript.ts#L55) | 旧 `ThreadDetail`、`State`、`directoryGroups`、`buildSessionSections`、`TRANSCRIPT_PAGE_SIZE` 和 `splitLatest` 未发现现行消费者。按导出符号清理，保留 Windows 目录规范化、折叠偏好和正文分页。 |
| [适配器](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/central.ts#L143)、[端口定义](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/ports.ts#L127) | `environmentLabels`、`archivedHistorySearch` 恒为真，仍控制 [工作台](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L2502) 多处标签、来源、过滤及 [历史搜索](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/sessionInspector.ts#L25)。去掉旧分支，继续展示来源并允许归档搜索。 |
| [操作历史](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/OperationHistoryPanel.vue#L75) | `showTarget` 还决定以服务端结果或所有本地已知项初始化列表。去掉标签开关时保留当前的服务端结果范围和[按 ID 查询表单](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/OperationHistoryPanel.vue#L207)，本地记录仅用于合并匹配项，防止混入其他会话。 |
| [环境类型](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/domain/environment.ts#L9)、[工具栏](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/ToolRail.vue#L17)、[工作台传参](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L2301) | `creationRestricted` 不再有生产写入，`restricted` 固定为假，`preferenceNotice` 固定为空。应用传入的 `canManageConnections` 恒真。可精简这些属性，保留真实的目标可管理性、连接状态、终端限制和平台管理权限。 |
| [外观](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/appearance.ts#L70)、[样式](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/style.css#L769)、[主题](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/theme.css#L1179)、[工作台样式](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace-ui.css#L335) | 检查只传默认假的 `hasManualOrder`、失去模板的 `.interaction-content` 和 `.batch-result`、无写入方的 `--central-height` 回退。删除前覆盖旧偏好、横屏、软键盘和窄窗口。 |

### L6 测试和夹具仍构造旧模式

[logout.mjs](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/logout.mjs#L18) 只遍历 `['central']`，却保留 `local`、v1 和两种版本的三元表达式。[workspace/fixture.mjs](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/workspace/fixture.mjs#L160) 仍创建 `local-epoch` 和 `target === 'local'` 回退。建议改用单一 v2 夹具，继续保留不同目标有相同 threadId 的用例，以及 [旧部署拒绝测试](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/domain.mjs#L143)。

**关键词误报。** 本机 SSH、`DirectSSHHosts`、`local_guard`、`local_activity`、本地存储、更新来源 `local` 与 `localAvailable` 均有现行含义。[本地签名更新](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/github-update.py#L306)和[手动登录辅助脚本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/codex-daemon-sign-in.cjs)应按各自功能维护。“待处理中心”描述操作入口，无需随部署名称改动。

## Central 去名清单

按基线的 573 个 Git 跟踪文件统计，忽略大小写查找连续子串 `central`。正文共 2,934 次，涉及 240 个文件。另有 90 个路径包含该词，正文与路径去重后共 265 个文件。统计含文档历史、测试、生成物和标识符。中文的“中心服务”“中心模式”“运行模式”等另做语义检查。

| 范围 | 正文命中文件数 | 正文出现次数 | 路径命中文件数 |
| --- | ---: | ---: | ---: |
| `backend/` | 46 | 437 | 51 |
| `frontend/src/` | 27 | 206 | 6 |
| `frontend/tests/` | 21 | 69 | 1 |
| `tests/` | 56 | 639 | 16 |
| `scripts/` | 23 | 168 | 3 |
| `docs/` | 57 | 1,358 | 11 |
| `examples/` | 6 | 29 | 2 |
| 其余 | 4 | 28 | 0 |

### N1 用户可见名称可以先统一

- 移除 [账号资料](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/AccountProfile.vue#L64) 的“运行模式”一行和 [固定传参](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/RcApp.vue#L674)“中心服务”。继续显示账号、身份、登录方式和工作区。
- 逐条更新 [连接教程](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/ConnectionTutorial.vue#L25)、[远程访问教程](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/RemoteAccessTutorial.vue#L227)、[连接表单](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/EnvironmentConnection.vue#L415)、[连接错误](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/connections.py#L85) 和 [服务错误](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/web.py#L230)。产品称 Codex RC，描述位置用“运行 Codex RC 的主机”和“SSH 目标”，凭据明确区分 Web 登录密码和 SSH 凭据。
- 更新 [OpenAPI 标题](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/web.py#L99)、[服务说明](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/examples/linux/codex-rc.service#L2)、CLI 帮助、README、安装与运维指南、当前开发约束。历史文档按版本标识，保留原始提交、命令和实测记录。
- [远程访问教程代码示例](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/RemoteAccessTutorial.vue#L29)直接展示 `central.toml`。这两处须随实际配置文件名调整，提前改动会引导用户编辑错误的文件。

### N2 内部命名按职责改，保留模块边界

- 前端可将 `CentralAdapter` 改为 `WorkspaceApiAdapter`，`bindCentralDevice` 改为 `bindDevice`，将 `CentralTools`、`CentralSettings`、`CentralStatusBar`、`CentralQuotaDetails` 和 `central-*` 样式改成按实际用途命名的组件与选择器。先核对路由、动态导入、样式和测试选择器，避免形成另一个无含义的统一前缀。
- [生成脚本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/package.json#L32) 的 `generated-central-api.ts` 可按版本命名为 `generated-api-v2.ts`。同步更新导入、[容器检查](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/container-job.sh#L49)与[身份调用清单](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/auth-call-inventory.mjs#L38)。从源契约生成，不手改生成文件。
- 后端 `codex_rc/central/` 可先整体改为 `codex_rc/server/`，继续独立维护目标授权、SSH 运行时、HTTP/WSS 和存储。单独提交移动和导入更新，再按职责拆分。尤其核对 [github-update.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/github-update.py#L327) 的 `W["CentralIdentity"]` 字符串查找、[打包脚本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/build-platform-probe.py#L83) 和[更新安装脚本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/install-github-update.py#L89)的路径、[发布脚本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/publish-central.py#L587)的构建来源校验。仅跑 Python 的直接导入测试无法覆盖这些引用。

还有三处容易漏掉的构建和运维依赖。

1. [平台探针](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/platform-package-probe.py#L79)查找 `CentralTools-*.js`。当前构建确实有此分块。移动组件时改为按构建清单查找，同时更新[按文件与函数记账的身份调用预算](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/fixtures/auth-call-budget.json#L2)，避免无关改名掩盖新增调用。
2. [打包流程](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/container-job.sh#L76)还用当前脚本构建旧提交。改入口文件名时，必须验证[旧源码目录中的入口选择](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/build-platform-probe.py#L46)及[公开配置模板摘要](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/assemble-linux-release.py#L48)。对旧程序执行升级和回退的[隔离夹具](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/portable-bundle-smoke.py#L180)应保留识别旧 Cookie 和路由的能力。
3. [原源码部署迁移](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/publish-central.py#L455)精确匹配带模式名的历史启动命令，第 488 行还按旧库名检查目录。保留用于识别旧部署的字面量，单独处理新模板。[现有服务示例](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/examples/usr-local/codex-rc.service#L9)显式注入模式，移除解析前要同步处理。

### N3 地址变更涉及登录、邀请、推送和发布验收

后端同时提供 [根路径和带前缀的页面及 worker](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/web.py#L634)。[应用导航](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/RcApp.vue#L44)根据当前路径选入口，第 660 行注册链接硬编码 `/central/?register=1`。[邀请与找回链接](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/app/accountRecovery.ts#L21) 从 `/central/` 开始。[启动脚本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/startApp.ts#L19)按路径注册不同的 Service Worker，而 [manifest](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/public/manifest.webmanifest) 已使用根入口。[发布探测](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/release_probe.py#L57)仍要求两个首页都匹配。

建议新链接统一使用 `/`、`/login`、`/?register=1` 和 `/sw.js`。下线旧路径前明确告知书签、已发送链接及已安装应用的处理方式，验证新标签打开注册链接、邀请片段消费后清理、旧标签刷新、推送点击、worker 作用域和发布探测。不要仅改模板里的可见链接，也不要恢复旧运行模式或增加自动迁移层。

### N4 命令行和配置仍传递单值模式

[源码入口](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/__main__.py#L67)、[运维 CLI](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/cli.py#L228)、[配置文件](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/config_file.py#L104)、[监控](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/monitor.py#L242) 和 [审计导出](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/audit.py#L163) 仍处理 `--mode central`、`CODEX_RC_MODE`、`mode` 或单值参数。`init-central` 也将模式写入了用户命令。[部署模板](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/examples/usr-local/central.toml#L3)显式设置模式，另一个[公开模板](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/examples/central.toml#L3)说明其可省略。

建议首先从当前教程和新模板中去掉冗余模式参数，给出一致的初始化命令。再统一源码和单文件入口、CLI 帮助、服务模板、诊断输出和运维脚本。旧参数要有清晰的拒绝信息，不能丢弃参数后悄悄启动另一套状态。`CODEX_RC_CENTRAL_DIR` 与 `mode` 的影响不同，前者用于定位现有状态，需按 N5 单独处理。

已停发的 Windows 服务端构建仍有[桌面控制器库名](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/desktop.py#L33)、[固定模式](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/desktop_service.py#L58)及[默认目录](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/platform/windows.py#L112)。单独决定这组代码的维护范围。Windows 的 `Local\CodexRC.Desktop` 是系统互斥量名称，Windows SSH 目标接入仍是现行功能。

### N5 持久化标识需要单独评估

| 对象 | 改名的直接后果和处理边界 |
| --- | --- |
| [数据目录](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/config.py#L26)、[发布记录](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/release_journal.py#L129)、[个人库](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/personal.py#L12) | `CODEX_RC_CENTRAL_DIR`、`~/.config/codex-rc/central`、`config/central.toml`、`state/central`、`central.sqlite3` 和追加的 `.personal.sqlite3` 共同定位已有数据。直接重命名可能使账号、设置、阅读进度和更新记录看似消失。 |
| [数据库定义](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/repository.py#L24) | 当前 schema 为 25。历史建表语句仍有 `local` 目标类型、`native_interaction_claims`、`local_bindings`、`local_legacy_operations`、`local_preference_imports` 和 `local_legacy_sources`。新建库也会执行相应建表步骤。[恢复](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/recovery.py#L92) 与 [审计](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/audit.py#L112)仍检查部分历史记录。改写旧步骤会让同一版本出现不同结构。 |
| [历史 Socket 标记](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/ownership.py#L98) | `legacy_local_socket` 用于校验历史清单的完整性，不授权直连。应保留该校验和明确拒绝旧目标的行为。 |
| [备份](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/backup.py#L102)、[登录](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/auth.py#L50)、[会话密钥](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/session_keys.py#L19)、[推送](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/notifications.py#L163) | 备份文件名、清单、加密附加认证数据和密钥派生标签中均有旧字样。字符串变化会影响既有备份、会话和推送数据的验证。还须盘点[操作输入版本](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_execution.py#L76)与[偏好作用域](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/preferences.py#L79)。 |
| [身份键](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/domain/scope.ts#L12)、[退出恢复](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/useLogout.ts#L12)、[待核对操作](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/operationJournal.ts#L31)、[页面历史](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/openSessionHistory.ts#L15)、[外观](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/appearanceStore.ts#L47) | `mode` 参与浏览器存储键或旧布局读取。删字段可能让刷新后的页面找不到未决操作或退出记录。先固定存储格式和作用域，再删运行时的单值参数，继续隔离用户、工作区、设备和目标。 |

建议把“产品和当前源码不再使用模式名”作为第一阶段验收目标，为已有格式、历史记录和负面测试列出精确例外。若连磁盘标识也需要清零，另立格式变更，使用隔离副本验证新装、旧库识别、备份校验、显式切换及回退。不要在普通重命名提交中删除表、重写旧迁移、重新初始化数据或自动寻找另一份数据库。

## 前后端契约与运维文档

### C1 部署声明仍允许 Local 和 API v1

[DeploymentView](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/schemas.py#L115) 允许 `mode ∈ {local, central}`、`apiVersion ∈ {1, 2}`。[服务返回](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/web.py#L255)固定为 `central`、`2` 和 `M8-candidate`。[OpenAPI](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/api-v2.json#L1302) 与 [TypeScript](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/generated-central-api.ts#L2009) 继承了过宽的类型，实际导出的 87 个路径全部位于 `/api/v2/` 下。前端[启动检查](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/deployment.ts#L25)严格要求 `mode === 'central'`，后端单独删字段会使该版本页面无法启动。

当前 [兼容检查](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/check-api-compat.py#L85) 通过。对当前契约的内存副本分别做两个独立实验，结论如下。

| 模拟变更 | 检查结果 |
| --- | --- |
| 两个枚举收窄为实际常量 | 报告 2 项类型或常量差异 |
| 从 `DeploymentView`、`HealthView`、`CentralDiagnostics` 删除 `mode` 以及对应的必填标记 | 报告 9 项差异，涉及部署、诊断、存活、就绪四个 GET，包括就绪的 503 响应 |

建议把部署探测改为核对协议版本和实际能力，保留 `messageLimits`、`sshTerminal`、独立的共享登录能力核验，以及遇到不支持版本时停止启动的行为。确认固定阶段名 `M8-candidate` 是否仍有消费者。前后端、生成类型、旧标签页升级、发布探测应一起验收，明确记录预期的不兼容项，保留其余兼容检查。

### C2 WebSocket 事件契约给出了错误地址

[事件生成源](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/events.py#L142)和 [events-v2.json](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/events-v2.json#L741) 指向 `/api/v2/tabs/{slot}/events`。[实际注册](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/events.py#L188)、[浏览器连接](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/central.ts#L766) 和 [OpenAPI 扩展](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/api-v2.json#L22688) 则使用 `/api/v2/events`。按独立事件文档开发的客户端将连错地址，现有工作台走正确路径。

隔离副本重新生成两份契约及前端类型，内容与基线一致。说明仅检查生成文件是否最新无法发现此处错误。建议修正事件生成源，从同一常量派生地址，用测试断言实际 WebSocket 路由、两份契约和浏览器连接一致，同时覆盖已验证的设备子协议。

### C3 当前操作说明混有旧版本行为

| 位置 | 已核对的差异与建议 |
| --- | --- |
| [用户手册第 300 行](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/user-guide.md#L300)、[CLI 提示](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/cli.py#L108) | 推荐了 `--mode central`。实际[单文件入口](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/platform-central-entry.py#L5)调用 [portable.main](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/portable.py#L232)。在隔离环境传入 `--mode central --check` 返回退出码 2，报告参数无法识别。普通服务启动示例应写 `codex-rc -c <配置文件>`。源码启动和维护子命令分别说明。 |
| [部署参考第 7、48 行](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/deployment-reference.md#L7) | 同页混用“当前 schema 22”和“启动升级至 v16”。[仓库版本与检查](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/repository.py#L451)区分基础 18 和完整 25，[服务装配](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/services.py#L53)使用完整版本。将旧升级说明移至历史，当前操作应明确版本核对、离线副本验证和回退步骤。 |
| [部署参考第 52、152 行](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/deployment-reference.md#L52) | “共同认领原生项目”易与 L3 的已停用实现混淆，旧队列描述也需按现行操作契约复核。分别说明实际生效的请求版本、操作去重和前端待发送流程。 |
| [部署参考第 107 行](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/deployment-reference.md#L107) | 仍描述固定 15 分钟再输入 Web 密码，与当前登录有效期内的策略冲突。按实际登录、设备、目标和授权版本核验行为重写。 |

## 数据一致性与交互正确性

### D1 · P1 旧连接代次被拒后，原标签页仍阻止下一条消息

**隔离复现，两段验证。** 在后端写入夹具中，用新操作 ID 和过期的 `connectionEpoch` 提交普通消息。[日志登记](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_journal.py#L225)先查重，再于插入前拒绝旧代次。结果为 HTTP 409、`STALE_SCOPE`，`turn/start` 调用 0 次，操作表新增 0 行，按 ID 查回执返回 404。异常经[执行层](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_execution.py#L167)和[统一错误处理](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/web.py#L117)映射为 `unverified / reconcile`。

在 Chromium 夹具中回放同一组响应。[客户端判定](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/api.ts#L35)只对明确的派发前拒绝解除阻塞。[命令存储](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/commandStore.ts#L320)因此保留未知记录。[自动核对](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/receiptChecks.ts#L4)完成 4 次查询后，发送按钮仍禁用。刷新同一标签页后又查 1 次，输入下一条仍无法发送。全过程只有 1 次 POST。该现象受[标签页日志](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/operationJournal.ts#L31)影响，服务端没有锁住其他客户端。

**建议与验收。** 在确知当前新 ID 尚未登记且没有派发的分支返回 `before_dispatch / correct`，让用户刷新连接并明确决定是否再发。保留派发后断线、已有同 ID 记录、作用域暂不可查时的核对流程。不能把所有 409 或随后的 404 解释成未发送。验收应分别模拟登记前拒绝和原生发送后丢回执，断言前者可继续输入，后者不会重复写入。

### D2 · P1 弹窗例外会静默覆盖另一设备的修改

**Chromium 模拟复现。** 初始版本 1 的例外列表为空。设备 B 将 `west/shared` 设为例外，服务端变为版本 2。设备 A 恢复焦点后延迟外观 GET，在响应返回前点击 `east/shared` 的“忽略此会话弹窗”。放行请求后，A 发出的 PUT 携带版本 2，列表却只剩 `east/shared`。模拟服务返回 200，B 保存的项消失。

[changePopup](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L1153)提前按旧快照构造整个列表。[savePersonal](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/appearanceStore.ts#L116)等待刷新、取新版本号，再覆盖旧列表。[服务端版本检查](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/appearance.py#L115)无法发现列表来自更早的版本。当推送跟随弹窗时，通知偏好也会受影响。

**建议与验收。** 保留用户想设置的目标、会话和最终开关值，刷新完成后在最新集合上只更新该项。若仍使用整份快照，提交与该快照配套的版本，冲突时提示核对。测试必须包含两个环境同名 threadId、同一项反向变更及双击，不能仅按 threadId 合并。

### D3 · P1 偏好清理异常会中断原生读取

[删除事件](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/sessions.py#L368)先移除 `states` 中的会话，再经[运行时回调](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/runtime.py#L322)同步清理[阅读位置、偏好和静音记录](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/preferences.py#L226)，随后才更新 `verified`、`created_here` 和 `removed_at`。[主动删除完成路径](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/lifecycle.py#L360)存在同样的顺序。

**隔离故障注入。** 给真实 [AppServer 读取循环](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/rpc.py#L140)依次输入模拟 `thread/deleted` 和另一条正常响应，让清理回调抛出 SQLite 异常。会话已从 `states` 移除，仍留在两个集合中且没有移除序号。读循环退出，另一条等待中的请求得到 `ConnectionResetError`。连接随后可能按策略恢复，已中断的响应仍然丢失。主动删除成功后被记为未知属于同源风险，未操作真实历史。

**建议与验收。** 将权威状态更新合并为一个操作，先完成失效和通知。派生数据清理要可重复执行，单独记录并有界重试。只重试清理，绝不重发原生删除。用个人库锁冲突、重复删除事件及后续无关 RPC 验证两条路径。

### D4 · P1 受限回执已人工核对，原会话仍可能无法发送

[无稳定原生身份的写入](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_execution.py#L113)按连接代次限定。断线或换代后，原 Web 所有者按精确操作 ID 可以拿到受限的未知记录。[后端测试](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_commercial_writes_receipts.py#L140)已证明人工核对可以成功，返回 `reviewed=true` 且 `threadId=null`。此时[服务端](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_journal.py#L321)已经解除对应未核对限制。

**源码与前端函数复现。** [操作面板](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/OperationHistoryPanel.vue#L100)允许按 ID 查询，但 [applyReceipt](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L763)跳过空 threadId 的命令。[按原会话核对](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/central.ts#L73)又拒绝不匹配的 ID。用实际解析和日志函数合成这组响应，同标签页刷新后仍有 1 条待核对记录。稳定账户恢复原作用域时可能正常恢复，创建会话操作也有独立规则。此项没有做完整双设备端到端复现。

**建议与验收。** 让明确的人工核对结果按当前用户、工作区、设备、目标、原操作 ID 和动作匹配唯一的本地待核对记录。仅解除该项的本地阻塞，保留未知结果及脱敏展示。不能将空 threadId 当成任意会话，也不能推断写入已成功。覆盖未登录、API Key、稳定账户恢复、非原设备和错误目标。[稳定账户离线时只能查询、无法核对的反例](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/test_commercial_writes_recovery.py#L134)也应保留。

### D5 · P1 点击发送后可能改投另一端刚启动的新一轮

[发送前刷新](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/commandStore.ts#L280)发现有活动轮次时，会替换 `expectedTurnId` 和 `inputVersion`。已运行的[浏览器用例](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/commercial-ui/composer.test.mjs#L548)明确要求新活动轮次接收原文字和图片，手动重发时也允许选择当下活动轮次。[用户手册](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/user-guide.md#L152)却说明另一设备启动新轮次后会停止发送。

**判断与建议。** 这是已验证的行为与承诺冲突，测试并未显示一次点击重复派发。建议用户在点击时已看见的活动轮次保持不变时允许直接追加。如果发送前发现轮次发生替换，保留草稿和附件，显示最新轮次并让用户确认。若产品决定始终追加到提交时的最新轮次，应同步修改按钮提示、手册及测试。分别覆盖空闲变运行、运行轮次替换、另一轮很快结束和手动重发。

### D6 · P2 阅读同步的开关、冲突和恢复顺序不一致

1. **关闭后仍有短暂读写。** [用户手册](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/docs/user-guide.md#L17)约定关闭后只用本标签页缓存。[初始值](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/appearance.ts#L59)却是开启，[工作台](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L500)没有等待服务端开关确认。Chromium 使用全新上下文，合成的账号设置已是 `syncReading=false`。正常返回设置时，打开长消息并向上滚动没有触发阅读接口。仅延迟 `/appearance`，相同步骤在响应返回前发出 1 次 GET、1 次 PATCH。[服务端](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/preferences.py#L185)核验目标和账户，但没有复核该开关。已在前台的其他设备也可能在[下次刷新设置](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/appearanceStore.ts#L90)前继续按旧值工作。
2. **冲突会吞掉更晚的滚动。** 在真实 [readingPositions](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/openSessionHistory.ts#L127) 配合模拟请求时，位置 A 的 PATCH 在途，本地已移动到 C，另一设备写入 B。A 收到 409 后，异常分支将当前的 C 一并标为非待同步。下次 `retry()` 不会再传 C。不能把“远端发生变化”等同于“本地最新位置已保存”。
3. **先到的正文可能错过恢复时机。** [同代次页面恢复](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L1833)可以先于账户偏好返回，账户作用域尚未就绪时仅查本地缓存。[正文打开](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/transcriptStore.ts#L323)后偏好再到达，相关监听更新布局。这一顺序有源码和函数级模拟证据，未做完整浏览器时序验证。

建议把“设置未知”单列为一种状态，确认开启前仅在标签页内记位置。若开关对整个账户即时生效，服务端也应以最新设置为准。给每次本地变更分配顺序号，冲突时只处理对应的提交，区分版本冲突和身份变化。可先渲染正文，在目标偏好就绪且用户尚未主动滚动时恢复一次，避免迟到的请求拖动正在阅读的页面。

### D7 · P2 容量诊断可能显示正常，写入已经被拒绝

[写入侧](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_journal.py#L165)统计每个目标的操作数，加上尚未纳入操作表的批次成员。[审计导出](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/audit.py#L108)只统计操作表。内存 SQLite 用同一目标的 8,999 条操作和 1,001 条 `skipped` 成员，实际用量为 10,000，已经满额。审计最大值仍为 8,999，未达到 90% 提醒阈值。

建议写入与诊断复用同一份计数定义和上限，覆盖 `pending`、`skipped`、`rejected`、`admitted` 及多目标分组。已进入操作表的成员只算一次。`sharedClaims` 等旧认领计数要标注历史含义。

### D8 · P2 异常增量被跳过后，实时正文可能缺段

[事件处理](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/events.ts#L149)在实时帧解析失败时继续尝试目录事件，无法解析就跳过。[实时合并](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/liveTranscript.ts#L63)不校验前后文本是否连续。函数级模拟中，同一订阅收到初始文本 A、中间增量 B 携带无法解析的 activity、合规增量 C，最终得到 AC。该结果限于异常帧或协议不匹配场景，未观察到正常 WSS 传输随机丢包。

建议只对已确认属于当前订阅且内容无法应用的帧触发一次有界重建，等新快照后继续。错误目标、旧代次和失效订阅继续丢弃。验收覆盖连续异常时不会频繁重连、不会重放写操作或唤醒历史会话。

## 工作台 UI 与 UX

以下均使用构建后的前端、Chromium 和[工作台模拟接口](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/workspace/fixture.mjs)。截图中的账号、终端、环境、会话和文本均为合成数据。点击截图链接可查看原始视口。

### U1 · P1 键盘焦点可以移到看不见的选项

在 844 × 390 的无触控窗口中打开含 12 个长选项的提问，聚焦第一项，连续按 11 次向下键。焦点已在最后一项，其上、下边界约为 1,064 和 1,152 px，视口高度只有 390 px。[复现截图](images/single-service-review/keys.png)仍显示列表开头。测试期间提交次数为 0。

[InteractionOptions.vue](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/InteractionOptions.vue#L19)移动焦点时禁用滚动，Enter 仍会确认活动选项。建议只滚动选项容器，使焦点项至少落在可视范围，避开固定底栏。测试首尾循环、长说明、缩放、输入法组合输入和 Enter 长按，方向键不得提交，确认时仅处理当前可见选项。

### U2 · P1 SSH 终端挡住模型与权限设置

在 1280 × 800 工作台打开合成 SSH 终端，再点击聊天底栏的模型按钮。读取对话框中按钮和下拉框的中心点，8 个控件中有 7 个命中对话框以外的元素。[复现截图](images/single-service-review/terminal.png)可见设置框大部分被终端覆盖。没有连接真实终端或发送命令。

[终端](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SshTerminal.vue#L833)的层级为 45，[通用遮罩](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/style.css#L1580)为 30。[工作台弹窗判断](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L1166)未纳入 [settingsRef](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue#L3214)，终端的 `inert` 也依赖此判断。建议统一管理顶层弹窗、输入焦点和 Escape，模态窗口打开时让终端不可交互且位于遮罩之下，关闭后按原位置恢复。验证鼠标、Tab 和粘贴的目标，不通过断开 SSH 解决遮挡。

### U3 · P2 读屏名称与可见文字不一致

`test:accessibility` 执行 7 个场景，登录、列表和连接管理未报违规，4 个聊天场景均报告 `label-content-name-mismatch`。实际按钮显示“默认”，读屏名称为“推理强度：undefined”。[CentralStatusBar.vue](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/CentralStatusBar.vue#L48)的文字使用了空值回退，`aria-label` 却直接拼接原值。模型字段缺失时也有类似风险。

建议让可见文本和可访问名称共享格式化结果。对缺字段、空值和有值分别做断言。修复后将[无障碍专项](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/workspace-accessibility.mjs)加入[容器测试列表](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/container-job.sh#L51)，另做深浅主题、对比度和真实读屏复查。自动扫描中的待人工判断项不计作通过。

### U4 · P2 历史定位后，搜索词和高亮不一致

在已加载消息中搜索 `alpha`，进入“搜索更早历史”，改搜 `beta` 并定位到已加载消息。[复现截图](images/single-service-review/search.png)显示 `beta` 被框选，工具栏仍是 `alpha` 和 `0 / 1`。[历史面板](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/HistorySearchPanel.vue#L151)向外发送了搜索词，[定位函数](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/sessionInspector.ts#L66)只接收两个 ID，[工具栏](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/MessageSearchPanel.vue#L26)继续按旧词计算序号。

建议同步已执行的词、命中集合和所选项，或明确退出原查找状态。验收时定位 `beta` 后应显示 `beta`、`1 / 1` 且上下跳转正确，取消历史搜索则保留原词。

### U5 · P2 窄窗口的鼠标用户失去手动扫描入口

同一无触控浏览器从 1280 × 900 收窄到 740 × 900，扫描按钮从 1 个变为 0。[复现截图](images/single-service-review/narrow.png)显示列表页只剩批量、排序、搜索和创建等操作。[列表按钮](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/WorkspaceListActions.vue#L121)由 `!mobile` 控制，下拉刷新依赖[触控事件](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/touchNavigation.ts#L143)。

建议保留可聚焦的紧凑刷新按钮或在更多菜单提供“扫描会话”和“刷新归档”。验证窄桌面、横屏、键盘和触摸都能触发操作，且扫描期间不会并发重复请求。

## 代码质量和架构

### Q1 让状态归属与业务流程一致

现有身份协调器、适配器、写入日志和目标读取预算值得保留。优先处理跨模块重复决策。下列规模按基线源码统计，只用于定位改动成本。

| 位置 | 规模与具体问题 | 拆分方向 |
| --- | --- | --- |
| [SessionWorkspace.vue](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/workspace/SessionWorkspace.vue) | 3,396 行，74 条顶层导入、89 个顶层具名函数、18 处顶层 `watch`。同一组件决定弹窗避让、设置写入、记录核销和目录恢复。 | 先抽出弹窗焦点管理和操作回执匹配，再把目录刷新与页面恢复拆为可模拟的流程。视图只传递用户意图，各自保持单一状态来源。 |
| [adapters/central.ts](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/src/adapters/central.ts) | 779 行。身份、目录、命令、回执和 WSS 共用大适配器。通用查询与命令查询对空 threadId 的要求不同。 | 以现有端口为界拆分请求和解析，对“正常记录”“受限记录”“不匹配”分别建模。继续由原有身份协调器统一查询。 |
| [domain.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/domain.py)、[runtime.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/runtime.py) | 分别为 1,282、1,001 行。会话事实、展示投影及连接恢复的变更范围大。删除的两条路径已出现相同风险。 | 提取可独立测试的会话失效操作、连接恢复决策和偏好清理。原生处理层只处理原生事实，外部存储失败不应破坏事件序列。 |
| [workspace-domains.mjs](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/frontend/tests/workspace-domains.mjs) | 5,715 行。夹具覆盖面很大，仍有旧模式和已退役队列的模拟成功路径。 | 按回执、偏好、终端、搜索、阅读等领域拆分。旧接口保留禁止调用的断言，可将完整模拟简化为意外调用立即失败。 |

### Q2 个人设置的普通读取会等待 SQLite 写锁

[异步路由](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/web.py#L341)持有主库上下文，直接调用同步 [account_appearance](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/appearance.py#L74)。GET 也会执行 `BEGIN IMMEDIATE`，因为首次读取可能把旧数据写入个人库。[个人库](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/personal.py#L12)每次打开连接并检查表，超时为 1 秒。

**隔离复现。** 先初始化临时个人库并成功读取，再用第二个连接持有写锁。同步调用读取函数等待约 1,003 ms 后抛出 503。该测量针对函数调用，未测量真实部署其他用户的延迟。同步调用发生在事件循环上，锁竞争时其他请求及 WSS 处理有被拖延的风险。

建议普通读取使用只读事务，把确需写入的首次导入与更新分开，参考[现有异步写入器](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/operation_writer.py#L81)限制等待和并发。保留事务内的身份、目标和版本复核。通过一条连接持锁、另一条连接读取、同时测量无关目标事件的方式验收。

### Q3 双设备测试在进入浏览器前失败

[双设备回执探针](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/probe-browser-receipts.py#L41)绑定随机回环端口，并把端口写入应用配置。[目录夹具](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/central_catalog_fixture.py#L382)却从 [browser_client.py](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/tests/browser_client.py#L7)取固定的 `__Host-rc-login-6202`，实际[登录逻辑](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/backend/codex_rc/central/browser_login.py#L8)根据应用端口取 Cookie。原脚本在准备连接时得到 401，预期为 202，尚未运行到浏览器断言。

在隔离副本中只让测试夹具使用该次配置的端口，同一套双设备、子代理交互和创建回执丢失场景通过，耗时约 36 秒。此对照没有修改仓库。建议夹具与应用使用同一端口规则，增加非默认端口测试，再把这条探针和 U3 的专项纳入常规检查。

此外，会话列表的 25 项测试均通过，但直接执行时出现两次在组件 `setup` 外注册 `onBeforeUnmount` 的 Vue 警告。建议用挂载测试包装依赖生命周期的组合函数，验证卸载后订阅和定时器已释放。

## 验证记录

在基线的临时源码副本中使用 Python 3.13.5、Node.js 22.23.5 和 Chromium。用隔离数据库、模拟 App Server 及本地回环服务验证，未读取生产配置或接入真实会话。

| 检查 | 本次结果 |
| --- | --- |
| 后端 `unittest discover -b -s tests -v`，启用 `-W error` | 共 605 项，596 项通过，9 项因需要 Windows Winsock 或本机 NTFS 跳过，0 项失败。先行的 109 项专项包含在此范围内。 |
| Ruff 0.17.6 `check` 和 `format --check` | 均通过，201 个文件的格式符合要求。 |
| 前端 `test:domain`、`test:session-list`、`test:auth-coordinator` | 分别 20、25、8 项通过。会话列表警告见 Q3。 |
| `test:auth-inventory`、`test:assets`、`test:fixture-assets` | 身份预算通过，17 个位置共 19 次调用或引用。资源留存和夹具资源测试通过。 |
| `quality:types`、`format:check`、`build`、`quality:budget` | 通过。原始 JS/CSS 总量 1,758,728 / 1,762,000 字节，余 3,272 字节。非终端部分 1,400,573 / 1,403,000 字节，余 2,427 字节。新增界面优先复用组件，检查实际打包结果。 |
| `quality:performance` | 5 类合成场景各 3 次，共 15 次。启动身份请求均为 1 次，启动总请求最多 22 次，普通业务阶段新增身份查询为 0。请求预算通过，不能据此推断真实广域网延迟。 |
| OpenAPI、事件契约与 TypeScript 重新生成，`check-api-compat.py` | 三份输出与基线一致，当前兼容检查通过。语义差异和模拟改动结果见 C1、C2。 |
| [事件投递探针](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/scripts/probe-event-delivery.py) | 3 项通过，覆盖 HTTP 就绪但 WSS 未投递、单目标故障与用户隔离、释放事件订阅。 |
| `test:accessibility` | **失败**。7 个场景有 4 个出现同一项可访问名称错误，见 U3。 |
| `probe-browser-receipts.py` | **原脚本失败**。仅在临时夹具对齐 Cookie 端口后通过，见 Q3。 |

附加验证使用临时探针和已有浏览器用例，步骤与观测值记录于 D1–D8、U1–U5 和 Q2。临时探针未加入仓库，建议将可复现案例转为回归测试。没有运行完整多浏览器矩阵、Windows 原生专项、真实 SSH 与原生会话操作、长稳压测、单文件打包、升级或线上发布。此处不作发布放行结论。

## 建议执行顺序

| 批次 | 改动范围 | 合并前检查 |
| --- | --- | --- |
| 1. 先固定复现 | 将 D1–D5、U1–U3 的触发条件写成可重复的测试，修正 Q3 夹具端口 | 同一用例在默认、随机端口都能进入业务断言。记录修复前的失败和对照，区分未派发、未知和人工已核对。 |
| 2. 解决影响日常操作的问题 | 分开修复写入回执、跨设备偏好、删除清理、焦点和遮罩。明确跨轮发送规则。 | 两客户端和原终端并行时只提交一次，不误清待办，断线后仍可核对，切换环境不污染同 ID 会话。 |
| 3. 并行清理低风险项 | L1–L6 中无消费者的实现、夹具及 N1 文案。C2 事件契约和 C3 手册勘误单独提交。 | 死代码清理不改变 v2 业务字段。更新后的事件契约指向真实路由，文案与命令可直接对应当前版本。 |
| 4. 处理剩余一致性与架构问题 | D6–D8、U4–U5、Q1–Q2。按业务流程分批拆分，随后执行 N2 内部重命名。 | 偏好延迟、冲突、慢目标、异常帧和窄屏回归通过。保留身份查询预算与构建体积预算。 |
| 5. 统一对外接口 | N3、N4、C1 作为一次明确的接口调整，协调前端、后端、模板、工具和说明。 | 旧标签页、邀请、登录、通知、CLI、Linux 单文件打包和回退验证完成。N5 所列持久化格式保留原值，另行变更时必须先演练恢复。 |

复查关键词时可以在仓库根目录运行以下只读命令。前两条固定审查基线，第三条用于在新提交上核对当前实现。检查命中项时分别标注“产品展示”“内部名称”“对外契约”“历史格式”“负面测试”及“其他业务含义”。

```bash
git grep -i -o central fff3c09 | wc -l
git ls-tree -r --name-only fff3c09 | grep -i central
git grep -n -i -E 'central|combined|local[-_ ]?target|中心服务|中心模式|运行模式|6201|/api/v1' -- backend frontend/src scripts examples
```

后续具体测试入口见[测试体系](testing.md)和[开发约束](https://github.com/wanguo99/codex-rc/blob/fff3c09825e0d61ad4d934d10a178037b105a3cd/AGENTS.md)。清理是否完成，优先看当前用户能否在单一工作台完成完整流程、契约能否准确描述它、已有状态能否被正确核验与恢复。
