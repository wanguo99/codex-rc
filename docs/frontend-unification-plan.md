# Codex RC 前端统一架构重构设计与实施计划

> 历史设计/实施记录：2026-12-07 已进一步决定 Central 所有目标仅通过 SSH，旧本机 Unix Socket 直连及独立 Local/combined 均已退役。当前规范以 [README](../README.md)、[维护重构计划](maintenance-refactor-plan.md) 及[本机 SSH 接入](central-local-target.md)为准。

> **当前下一阶段：** [AUTH-P0 认证上下文及工作台请求调度专项](session-authentication-refactor.md)。在现有唯一前端上集中身份生命周期、移除正常读写的额外身份请求、统一恢复与取消，再优化首屏；不降低服务端身份与对象核验。历史双模式方案不作为新实现依据。

- 文档版本：v1.3（U5a 主体完成，补充 U5b–U7 工作交接及最终发布验收安排）
- 原始设计基线：`b297f79`，1.0.0-rc.5 双模式候选验证版
- 本轮开发交接基线（2026-12-04）：`d910010`；实际进展以 [阶段验证记录](frontend-unification-progress.md) 及 Git 历史为准。
- 适用范围：Local 及 Central 的 Web 前端；Linux Codex CLI、既有共享 App Server、后端部署与权限边界保持不变。
- 本文是后续开发的实施依据，不表示统一架构已经实现。实施时逐阶段测试、提交、推送，未通过阶段验收不得删除旧实现。

## 1. 背景与目标

当前两种部署均使用 Vue 3、TypeScript、Vite 和同一套前端静态构建产物，也共享部分 UI、主题和工具函数，但仍分别维护两套会话工作台。早期 Local 优先实现单 Linux 用户直连，随后 Central 从独立 Web 用户、多个 SSH 环境和作用域隔离出发实现中心会话管理。两套高层页面长期并行导致功能、布局和交互修改需要重复实现。

目标是**一套前端应用、一套会话工作台、一套公共业务逻辑，按服务端真实能力显示功能**：

1. 同一会话能力只实现一次，包括目录、搜索筛选、列表排序、对话、输入、模型状态、人工交互、生命周期等。
2. Local 默认使用唯一的本机运行环境，隐藏环境切换、SSH 资产管理和 Central 平台用户管理；Central 在同一工作台上显示相应扩展能力。
3. 统一 UI、交互状态、错误、响应式布局、数据模型和操作生命周期；差异放在边界适配层，不在公共组件中堆积模式分支。
4. 保留所有已验收能力和安全约束。不以统一界面为理由开放原本不支持、未验收或未经授权的操作。
5. 两种后端模式继续通过各自现有启动参数、配置文件、端口和身份模型运行。仍无需 sudo；Central 不要求远端另装 RC Client。

**本次不重构 Codex 原生执行协议、不合并 Local/Central 用户数据库、不改变 SSH 信任范围、不重新定义永久删除、权限申请和中断的安全策略。不引入新的 UI 框架、状态管理框架或运行时依赖，除非独立评审确认必要。**

## 2. 现状核对

### 2.1 当前应用入口和边界

根据基线源码：

- `frontend/src/startApp.ts` 查询 `GET /api/deployment`，按模式挂载 `App.vue` 或 `CentralApp.vue`；两者均打包在同一前端构建中。
- Local 由 `App.vue` 同时承担登录、导航、目录、实时同步、消息、操作及页面组合。
- Central 由 `CentralApp.vue` 承担账号、导航、SSH 环境管理；`CentralSessions.vue` 承担会话目录和对话，`CentralControls.vue` 承担消息与操作，另有中心专属交互、生命周期、状态栏组件。
- 两种服务分别通过现有 `/api/v1` 和 `/api/v2` 的 HTTP/WS 接口连接后端，协议、数据作用域和读写生命周期不完全相同。

以下图表示当前前端组件与其调用的已存在接口，不代表新设计已经落地。

```mermaid
flowchart TD
    B["浏览器：同一 Vue/Vite 构建"] --> D["startApp.ts<br/>GET /api/deployment"]
    D --> L["App.vue<br/>Local 工作台"]
    D --> C["CentralApp.vue<br/>账号 · SSH 环境"]
    C --> CS["CentralSessions.vue"]
    CS --> CC["CentralControls.vue<br/>CentralInteractions / Lifecycle / StatusBar"]
    L --> U["已有公共组件<br/>ChatItem / ComposerInput / WorkingIndicator / 标签 / 队列"]
    CS --> U
    CC --> U
    L --> A1["HTTP /api/v1<br/>WS /api/v1/events"]
    CC --> A2["HTTP /api/v2/targets/{targetId}/..."]
    CS --> A3["HTTP /api/v2/threads<br/>WS /api/v2/events"]
    A1 --> BL["Local 后端<br/>当前 Linux 用户"]
    A2 --> BC["Central 后端<br/>Web 用户/目标授权"]
    A3 --> BC
    BL --> S1["本机 Codex 控制 Socket"]
    BC --> S2["授权 SSH StreamLocal<br/>目标 Codex 控制 Socket"]
```

### 2.2 源码规模与重叠点

基线行数用于识别维护成本，不作为简单删行数的验收指标。

| 模块 | 当前实现 | 基线情况 |
| --- | --- | --- |
| 根工作台 | `App.vue`、`CentralApp.vue` | 约 3991 / 1067 行，认证和导航重复 |
| 会话主界面 | Local 内嵌于 App、`CentralSessions.vue` | Central 约 2241 行，目录、详情、加载状态重复 |
| 会话操作 | Local 内嵌于 App、`CentralControls.vue` | Central 约 634 行，输入操作流程重复 |
| 会话行与分组 | `SessionRow.vue`、`GroupHeader.vue`、`sessionGroups.ts`、`centralCatalog.ts` | 排序工具部分共享，列表投影与行模板不统一 |
| 聊天与输入 | `ChatItem.vue`、`ComposerInput.vue`、`WorkingIndicator.vue`、`transcript.ts` | 已有公共基础，调用逻辑与内容组合不同 |
| 交互 | `InteractionPanel.vue`、`PendingCard.vue`、`CentralInteractions.vue`、`InteractionOptions.vue` | 显示、快捷决策和请求生命周期部分重复 |
| 模型、额度、权限 | `StatusBar.vue`、`CentralStatusBar.vue`、`CentralSettings.vue` 等 | 目标作用域、权限和额度缓存不同 |
| 生命周期及批量 | `LifecycleDialog.vue`、`threadLifecycle.ts`、`CentralLifecycle.vue`、`CentralBatch.vue` | UI 与操作执行、批量限制重复 |
| 状态与偏好 | `sessionCatalog.ts`、`preferencesSync.ts`、`centralScope.ts`、`centralPreferences.ts` | Local 单目录；Central 多环境/连接代次/账号作用域 |
| 常用提示词 | `ComposerInput.vue`、`App.vue`、`CentralSessions.vue`、`CentralControls.vue` | 共用编辑和直接发送组件，列表目前在页面内存中，缺少服务端持久化 |
| 通用底层 | `api.ts`、`style.css`、`theme.css`、`workspace-ui.css`、`sessionSorting.ts`、`sessionTags.ts` 等 | 已共享，应继续重用 |

问题不是使用了两个构建，而是高层工作台、业务状态机和数据投影仍有两套代码。仅抽取 CSS 或在两套页面上同步修改不能解决问题。

### 2.3 API 和实时数据差异（必须由适配层处理）

以下由 `docs/api-v1.json`、`docs/api-v2.json`、`backend/codex_rc/web.py` 和 `backend/codex_rc/central/` 核对。路径省略前缀时分别为 v1、v2；Central 的目标会话接口包含 `/targets/{target_id}`。

| 领域 | Local v1 | Central v2 | 统一处理 |
| --- | --- | --- | --- |
| 登录身份 | `auth/session` 返回 Linux/Web 身份、认证模式、设备、permissions/role | `auth/session` 返回 Web 用户、workspace、deviceId、needsConfirmation | 适配为登录身份及功能权限，原始身份不可混淆 |
| 运行环境 | 固定本机，无 SSH 环境目录 | `targets`、SSH 登记/连接/凭据、用户授权 | Local 内部合成一个只用于前端路由的本机环境；Central 使用真实 targetId |
| 目录与搜索 | 主列表合并 `state` 活动快照和 `threads?kind=catalog` 元数据页，显式归档视图使用 `threads?kind=archived` | `targets` 返回已登记环境，`threads` 聚合可管理在线目标的目录首页，后续页按目标读取 | 设备清单、查询结果和每个目标的读取状态分别建模 |
| 实时事件 | `/api/v1/events`，schemaVersion=1 的状态/事件，必要时重新读快照 | `/api/v2/events`，targets.changed 及目标 epoch/revision 等版本 | 对应订阅适配器，统一输出作用域化通知/失效信号 |
| 会话详情 | `threads/{id}` 详情、`transcript` | 目标 `threads/{id}/control`、`details`、`transcript` | 统一详情模型；历史只读与原生执行状态分开 |
| 历史/分页 | 带游标的 transcript/turn/items/activity | 目标、thread、epoch 绑定的 transcript/activity/items | 游标不解析、不跨目标或查询使用 |
| 消息和中断 | messages/interrupt/resume，公共 api.ts 管理 v1 操作 ID/结果 | 目标 messages/interrupt/resume，显式 operationId、epoch/Turn 校验及操作日志 | 统一发送/停止 UI；各适配器保留原生安全请求体与确认语义 |
| 人工交互 | interactions、responses，按 thread 和原生请求定位 | 目标 interactions、responses，附目标和连接代次 | 一个独立 Pending Store，人工确认、事件完成、并发/过期检测一致 |
| 新建和生命周期 | threads POST、PATCH/DELETE、archive/unarchive | 目标 threads POST、rename/archive/unarchive/DELETE | 两种模式均选择已授权工作目录，Central 另选运行环境 |
| 模型、额度、权限 | account/limits、thread settings/models/permission-profiles、workspaces | 目标 `account`、`limits`、settings/models/permission-profiles、directories | 公共状态栏按目标缓存，能力缺失不显示 |
| 标签偏好、批量、排序 | preferences CAS；客户端批量逐项执行 | 目标 preferences CAS、batch（单目标/最多 20） | 共用批量面板与结果分类，保留各自服务端规则 |
| 操作核对 | v1 operations/{operation_id} 及浏览器持有未决 ID | 目标 operations、operation-history、review | 统一结果展示；仅在支持范围内显示历史或人工核对入口 |
| 专属能力 | 显式高阶能力门控的 fork/compact、Local 配对/SSH-only 等 | 独立平台用户、近期 Web 身份确认、SSH 环境管理等 | 能力声明控制显示，不模拟不存在的后端 API |

## 3. 架构决策：公共工作台 + 强类型适配器

### 3.1 目标架构

选择共用**单一应用根组件和统一会话工作台**。既不是让 Local 伪装成 Central 后端，也不是让 Central 降级到只支持单目标的 Local 数据结构。

```mermaid
flowchart TD
    I["startApp.ts<br/>部署发现与兼容检查"] --> R["RcApp.vue<br/>统一应用壳、身份、导航、主题"]
    R --> G["LoginGate / Account / Devices<br/>按认证能力选择表单"]
    R --> W["SessionWorkspace.vue<br/>唯一会话工作台"]
    R --> E["EnvironmentPage / PlatformUsers<br/>仅具相应能力时挂载"]
    W --> UI["公共 UI<br/>SessionList · ChatView · Composer<br/>InteractionCenter · StatusBar · Lifecycle"]
    UI --> STORE["统一领域状态和用例<br/>Catalog · Transcript · Operations · Interactions<br/>Preferences · Drafts · Usage"]
    E --> PORT["强类型前端 API Ports<br/>Capabilities + Auth + Environment + Session"]
    G --> PORT
    STORE --> PORT
    PORT --> LA["LocalAdapter<br/>v1 HTTP / WS"]
    PORT --> CA["CentralAdapter<br/>v2 HTTP / WS"]
    LA --> LB["既有 Local 后端"]
    CA --> CB["既有 Central 后端"]
    LB --> LSOCK["Linux 当前用户 Socket"]
    CB --> SSOCK["授权 SSH 目标 Socket"]
    classDef optional fill:#f4f4f4,stroke:#666,stroke-dasharray:5 5
    class E optional
```

虚线样式节点表示可选功能页，其他节点表示两种模式共同使用的模块。箭头表示组件使用或调用方向，不表示绕过后端授权的转发接口。

### 3.2 推荐实施路径

- **以 Central 的多目标作用域模型为基础**：公共 SessionRef、连接代次、用户/设备隔离必须天然支持多环境，避免把多目标功能重新塞进裸 threadId 的状态。
- **以 Local 和 Central 已有最佳交互为共同验收基线**：不简单复制某一个页面覆盖另一个。把现有公共组件和较好的 UI 抽取后，合并业务逻辑。
- **U2 先跑通两种部署的同一个只读页面**。在独立开发入口完成登录、列出会话、打开最近消息。之后按用户操作迁移，逐项验收。每次加载只挂载一个工作台，旧入口保留到回退演练通过。
- 继续使用 Vue 3 Composition API 和现有响应式机制，优先 `provide/inject` 的类型化服务、局部 composable 和明确生命周期；不为此扩大第三方依赖。
- 不要求马上统一服务端 HTTP 版本；适配器解决 API 差异。如果迁移发现真实的数据契约缺口，再评审向后兼容的窄 API 补充，不建立通用 JSON-RPC 透传。

### 3.3 建议目录（目标，不是当前文件清单）

```text
frontend/src/
├── main.ts / startApp.ts
├── app/
│   ├── RcApp.vue                  # 唯一根工作台
│   ├── LoginGate.vue              # 根据 AuthCapabilities 渲染
│   ├── AppShell.vue / Navigation.vue
│   ├── capabilityRegistry.ts
│   └── identityContext.ts
├── domain/
│   ├── session.ts                # SessionRef、ThreadSummary、Turn 等
│   ├── environment.ts
│   ├── operation.ts
│   ├── interaction.ts
│   └── capabilities.ts
├── adapters/
│   ├── ports.ts                  # 小而明确的语义接口
│   ├── local/
│   │   ├── LocalAdapter.ts
│   │   ├── mapping.ts / events.ts
│   │   └── operations.ts
│   └── central/
│       ├── CentralAdapter.ts
│       ├── mapping.ts / events.ts
│       └── operations.ts
├── stores/
│   ├── catalog.ts / transcripts.ts
│   ├── interactions.ts / operations.ts
│   ├── preferences.ts / drafts.ts
│   ├── environments.ts / usage.ts
│   └── connection.ts
├── workspace/
│   ├── SessionWorkspace.vue
│   ├── SessionList.vue / SessionRow.vue / GroupHeader.vue
│   ├── ChatView.vue / TranscriptView.vue
│   ├── Composer.vue / ComposerInput.vue
│   ├── InteractionCenter.vue / InteractionOptions.vue
│   ├── StatusBar.vue / LifecycleDialog.vue
│   └── BatchPanel.vue / OperationHistory.vue
├── features/
│   ├── environment/             # 现有 SSH 登记、连接、凭据管理
│   ├── platform-users/          # Central 管理员
│   └── account/                 # 统一账号入口、模式专属操作
└── shared/
    ├── UI、主题、Markdown、图片预览等现有公共组件
    └── typed HTTP、格式检查、键盘/焦点等通用工具
```

不做形式化大规模移动文件。迁移阶段按功能边界逐步移动，优先保留稳定组件公开接口；只有在新模块真正接管调用后删除旧模块。

## 4. 统一数据模型和适配器契约

### 4.1 作用域模型（最关键的迁移不变量）

```ts
// 设计示意，实施阶段根据生成的协议类型细化。
type DeploymentMode = 'local' | 'central'
type EnvironmentRef = { environmentId: string }
type EnvironmentScope = EnvironmentRef & { connectionEpoch: string }
type SessionRef = EnvironmentScope & {
  threadId: string
}
type IdentityContext = {
  principalId: string        // 已验证的 Web/Linux 身份，不使用显示名称
  deviceId: string
  workspaceId?: string       // Central 当前个人工作区
  generation: number         // 前端身份/登录代次
}
```

LocalAdapter 将本机标识规范化为固定的内部环境 ID，例如 `local`，以已验证的 v1 状态 epoch 标识连接代次。这个合成 ID **仅用于前端归一化**，不传入 v1 接口，不创建虚假 SSH 环境。CentralAdapter 使用服务端真实 targetId 和 epoch；后端 targetId、原生 Thread ID、原生请求 ID 始终原样传递。

每个工作台实例绑定已验证的身份、设备和身份代次。身份失效时卸载订阅、取消读取、清空该实例的可见数据并丢弃迟到响应。不同数据在重连时有不同的恢复规则。

| 数据 | 归属与有效期 | 重连后的处理 |
| --- | --- | --- |
| 运行环境清单 | 当前 Web 用户和工作区内的 `EnvironmentRef`，设备可以离线 | 从授权设备清单重新核实。撤权或退出立即移除对应数据和入口 |
| 标签、置顶、手动排序、已读 | 使用后端返回的不透明偏好 `scope` 和 `revision`。Local 保留当前 Codex 账号及允许列表投影，Central 另按用户、工作区、目标隔离 | 新 epoch 重新读取同一账号的已保存设置。账号无法核验时停用共享写入，Central 使用连接内偏好，Local 保留已有本机降级，跨身份复用前核实归属。写入沿用各版本 CAS，Central 还校验当前 epoch |
| 常用提示词 | 已认证的 RC 账号级数据，独立于目标、Codex 登录账号、会话及连接 epoch | 登录后自动读取；切换目标和 SSH 重连继续使用同一列表；切换 Web 身份重新加载。详细约定见第 6.4 节 |
| 当前选择、草稿、图片、消息页、审批与待发送动作 | 在线 `SessionRef` 归属当前身份实例。读游标另绑定查询，审批另绑定请求键，发送或停止按接口绑定预期 turn | 浏览器短暂掉线、身份和目标 epoch 核实相同时可恢复内存草稿和阅读位置。目标换代即取消旧读取、使旧审批和发送动作失效，重新取快照。其他目标的输入与滚动位置保留 |
| 已提交且结果未知的操作 | 保留原 operationId 与原操作归属。Local 沿用设备限定的未决 ID，Central 通过已授权用户、工作区及目标查询操作日志 | 换代或恢复网络后按原 ID 只读核对。目标离线时可使用后端支持的日志查询。显示“结果待核对”，不以换代、刷新或用户查看作为执行成功的依据，不重发 |

- 在线会话键包含环境、epoch 和原始 Thread ID。设备管理和操作日志使用对应的持久引用。不同设备出现相同工作目录或会话名称时仍各自归属于原环境。
- 目标不可用、目录尚未物化、只读历史和已加载活动会话不能被混为一种连接状态。加载历史不能自动执行恢复。
- 可显示的原生 Thread ID 与复制到终端的命令保持原义，不显示内部复合键。

### 4.2 端口接口

按语义拆分，而非一个允许任意请求的通用 api client。界面与 Store 只依赖 Ports，不知道 URL、HTTP 版本或原生 RPC 方法。

```ts
interface SessionCatalogPort {
  listEnvironments(signal: AbortSignal): Promise<EnvironmentSummary[]>
  loadCatalog(query: CatalogQuery, signal: AbortSignal): Promise<EnvironmentCatalogResult[]>
  scan(environment: EnvironmentScope): Promise<ScanResult>
  subscribe(listener: (event: WorkspaceEvent) => void): () => void
}
interface TranscriptPort {
  read(ref: SessionRef, query: TranscriptQuery, signal: AbortSignal): Promise<TranscriptPage>
  readActivity(ref: SessionRef, turnId: string, query: PageQuery, signal: AbortSignal): Promise<ActivityPage>
}
interface SessionCommandPort {
  send(ref: SessionRef, input: MessageInput, context: OperationContext): Promise<OperationResult>
  interrupt(ref: SessionRef, context: OperationContext): Promise<OperationResult>
  resume(ref: SessionRef, context: OperationContext): Promise<OperationResult>
}
interface InteractionPort {
  readPendingIndex(scope: EnvironmentScope, signal: AbortSignal): Promise<PendingIndexSnapshot>
  pending(ref: SessionRef, signal: AbortSignal): Promise<PendingSnapshot>
  respond(ref: SessionRef, request: InteractionRef, answer: UserAnswer, context: OperationContext): Promise<OperationResult>
}
```

`EnvironmentCatalogResult` 为每个目标保留环境引用和读取结果。成功页含已核实的 epoch、会话与分页游标；不可用结果只含目标和故障状态。整次请求失败单独上报。Store 将结果与已授权设备清单合并，按第 6.1 节显示设备状态。

其他独立 Ports：Auth、EnvironmentManagement、SessionLifecycle、Queue、ModelSettings、Usage、Preferences、Operations、Notifications。每个接口拥有请求/响应 DTO、可取消读取、能力检查和明确错误语义。现有两个生成类型文件仍是各自 Wire DTO 的事实来源；`domain/` 不直接导入任意一套生成文件，只有本模式的适配器导入、检查并转换对应 Wire DTO。

适配器不得伪造能力、转换为不受支持的写操作，或在目标不可用时自动回退到其他目标。TypeScript 中未支持能力采用可辨识的能力类型，要么不存在该端口，要么返回明确 unsupported，不实现空函数假装成功。

### 4.3 读写一致性与错误口径

公共 Store 统一处理加载、成功、空数据、过时、离线、冲突、未授权、过期、已拒绝、未确认等状态，但各适配器保留原来的后端约束。

| 类别 | 共同规则 |
| --- | --- |
| 纯读取 | 可以有界重试、取消；页面和作用域变更后忽略旧响应；不为排序读取全部历史 |
| 消息/新建/审批/删除等写操作 | 操作 ID、原始范围和期望版本必须匹配；不自动重放一般失败或未知结果 |
| v1 操作 ID | 继续使用既有 `api.ts` v1 幂等和结果核对策略。公共 Store 不额外生成冲突的第二套 ID |
| v2 操作 ID | CentralAdapter 管理明确的 operationId、目标/epoch/Thread/Turn 与服务端操作日志核对 |
| 近期 Web 身份确认 | 只在 Central 后端明确返回 `RECENT_AUTH_REQUIRED`（操作尚未执行）后，用户确认才允许重试一次。不得扩大为普通 HTTP 403 重试 |
| 生命周期 | 运行中、待交互或状态未知禁止危险删除；删除只能手动确认；永久删除验收继续只做模拟 |
| 人工交互 | 红点独立于已读；只有原生 resolved/取消等事件确认才清除；审批绝不自动批准 |
| 偏好 | v1 与 v2 各自保留 CAS，公共 Store 实施同样的冲突提示及刷新，不覆盖其他浏览器最新记录 |

### 4.4 统一实时流

```mermaid
sequenceDiagram
    participant UI as 公共会话工作台
    participant Store as 统一领域 Store
    participant Adapter as 当前模式适配器
    participant API as 既有 HTTP 与 WS
    UI->>Store: 进入已授权会话
    Store->>Adapter: 作用域化目录及最近消息
    Adapter->>API: v1 或目标化 v2 请求
    API-->>Adapter: 快照/游标/版本
    Adapter-->>Store: 归一化 DTO
    Store-->>UI: 更新当前会话，不改原生 ID
    API-->>Adapter: 实时通知或目标版本变化
    Adapter-->>Store: 校验身份和 epoch 的事件
    Store->>Store: 增量合并或有限失效刷新
    Store-->>UI: 同步消息、状态、待交互
```

v1 的精确增量事件不强行降级为全量轮询；v2 的版本失效不假装是完整数据增量。公共 Store 接受不同事件族，决定哪一小部分读取失效。事件高频时合并刷新，保持排序稳定和默认最新消息定位。

### 4.5 跨会话待处理通知

当前 Central 横幅从 `CentralSessions.vue` 的 `pendingRows` 取得候选项。其来源是当前搜索、归档视图及已加载页里的目录行，`targets.changed` 仅提供目标版本。浏览器在 A 输入时，即使当前列表排除了 B，也需要收到 B 的待办。

1. 在已登录工作台维护一个与列表查询无关的待处理索引，按当前身份、目标、epoch、threadId 和原生请求键去重。索引只带定位、来源展示和状态所需的元数据，详情仍走原会话交互接口。关闭横幅仅改变显示状态，红点随权威请求状态更新。
2. Local 从已授权的活动快照及连续事件生成索引。Central 在 U0 用“被搜索排除”和“位于未加载页”的会话证明发现范围。若现有契约无法覆盖，在 U2 补充受认证、按目标授权的只读摘要，采用现有 WS 目标版本失效通知刷新。摘要基于已同步的活动状态，尊重账号、允许列表和目标权限；不遍历历史页，不为获取摘要唤醒会话。
3. 快照标明各目标的 epoch、版本和完整性。若有分页，按同一版本读完才可用“缺席”确认请求结束。读取失败、版本缺口或断线时标记待核对，禁用旧决定并按目标重读；撤权则立即清除该目标可见数据。浏览器 Web Push 的送达或缺失不作为请求状态的依据。
4. 横幅不移动焦点，不切换会话。默认收起时即可手动使用原生允许的一次性同意或拒绝。显示快捷按钮前按需核实该请求的可用选项和上下文；展开可读详情。用户提交时校验当前身份、目标、epoch 和请求键，终端先处理则更新状态。编辑器中的 Enter 及输入法确认键仅由编辑器处理。

## 5. 按功能能力显示，而不是复制两套 UI

### 5.1 能力体系

组合三层能力，统一导航注册表、按钮、菜单和面板的渲染：

1. **部署能力**：该模式是否实现该功能，如 SSH 环境、平台用户、Local 配对等。
2. **账号权限**：当前用户、设备、角色、目标 grant 能否使用。
3. **会话/目标可用性**：已核验连接、原生协议能力、会话状态、审批上下文和 operation 状态约束。

```ts
type FeatureAvailability =
  | { kind: 'hidden' }     // 未实现、不适用或无权限，界面不挂载
  | { kind: 'disabled'; reason: string } // 功能存在但当前状态不能执行
  | { kind: 'enabled' }
```

严格区分 **功能不存在** 与 **暂时无法使用**。前者不显示，符合用户要求；后者应保留适当入口并显示原因，如已断开环境可连接、待处理真实审批、未确认操作、正在执行不能删除等。不要因网络暂时失败而隐藏目标、误删待处理提示或伪造无会话。

公共组件不通过 `if (mode === 'central')` 选择另一份业务实现。模式分支只允许出现在部署发现、Adapter 工厂以及确需模式专属的 Feature 模块。未授权模块不仅不渲染，也不挂载、不订阅、不预取其 API，不留下隐藏菜单快捷键。后端认证、对象授权、白名单和安全校验始终生效，前端隐藏不是安全控制的替代品。

### 5.2 目标能力矩阵

“显示”仍需满足账号/目标/会话权限及真实后端能力；不保证所有状态下可执行。

| 功能区域 | Local | Central | 公共实现策略 |
| --- | --- | --- | --- |
| 会话工作台、聊天、输入、活动计时、停止 | 显示 | 显示 | 一套组件 |
| 发现、搜索、分页、状态/目录/标签筛选、排序 | 显示 | 显示 | 一套 Catalog Store；Central 增加环境筛选 |
| 目录分组和拖动排序 | 显示 | 显示 | 同算法；同名目录跨环境不合并，拖动限本环境及允许范围 |
| 交互横幅、快捷同意/拒绝、问答、键盘 | 显示 | 显示 | 一套交互组件及请求状态机，保留人工确认和上下文校验 |
| 历史分页、执行记录、时间戳、复制 ID/恢复命令 | 显示 | 显示 | 一套 ChatView，原生 ID 不修改 |
| 新建、恢复、归档、删除、标签、批量管理 | 显示 | 显示 | 公共对话框+各后端资格规则；Central 新建明确选目标 |
| 模型、Fast、权限、上下文、额度 | 显示 | 显示 | 公共状态栏；按当前目标缓存，未知不伪造 |
| 队列、图片、提示词、输入历史 | 显示 | 显示 | 共用 Composer；能力级门控 |
| 运行环境筛选/环境名称 | 不显示唯一内部目标选择 | 显示真实已授权环境 | 多环境拓展槽，不复制列表 |
| SSH 环境登记、连接及凭据 | 不显示 | 显示 | 复用现有 Central 环境管理组件 |
| 平台用户管理 | 不显示 | 仅平台管理员 | 独立功能页，不提供跨用户会话能力 |
| Web 安全确认 | 不显示 Central 专属机制 | 按敏感操作要求弹窗 | AuthPort 负责能力和事件 |
| Local Token、SSH-only 或配对 | 按已启用模式及权限显示 | 不显示 | 登录与设备页的能力插槽 |
| 设备、用户资料、密码修改、退出 | 按真实认证方式 | 按真实认证方式 | 共用账号入口，不硬编码认证字段 |
| 目标操作全量历史、离线核对 | 仅真实支持的查询/核对 | 按目标权限和既有 API | 一个操作记录 UI，缺失入口隐藏 |
| fork/compact | v1 已明确门控的情况 | 当前不支持时隐藏 | 不新增未验收端点，不以其他能力绕过 |
| PWA/通知/静音 | 按部署有效配置和身份 | 按部署有效配置、身份及环境 | 一套通知展示，保持各自授权范围 |

实施时按**具体动作**登记权限来源、隐藏条件、临时禁用原因、请求和回归断言。以下是首批契约，U0 用同样的列补齐上述其余功能。路径省略版本前缀，表中的“目标下”指 Central 当前已授权的 `/targets/{target_id}`。

| 动作 | Local 数据或请求 | Central 数据或请求 | 显示与禁用 | 验收断言 |
| --- | --- | --- | --- | --- |
| 查找会话 | `GET /state` 与 `GET /threads?kind=catalog` | `GET /threads`，后续页读取目标下的 `GET /threads` | 有读取权限可搜索，结果绑定查询和目标 | 搜索空结果只清空搜索结果，待办仍可见；打开历史仅发生读取 |
| 选择运行环境 | 工作台使用本机内部引用 | `GET /targets` | 仅 Central 显示目标选择；不可管理的设备不提供管理动作 | Local 零设备目录请求；Central 切换设备清空旧目录选项 |
| 选择工作目录并创建 | `GET /workspaces` → `POST /threads`，使用所选 `workspaceId` | 目标下 `GET /directories` → `POST /threads`，使用候选 `cwd`、当前 epoch 与 operationId | Local 需 manage，Central 需可管理目标。两者都显示目录选择，候选未加载、过期或未选时禁用创建 | 弹出时取当前目录；切换目标后的迟到响应不能启用旧选择；一次确认只创建一次 |
| 发送、停止 | 会话下 `POST messages`、`POST interrupt`，需 message | 目标会话下同名动作，带 epoch 和预期 turn | 无写权限隐藏。停止限当前活动 turn，断线或结果待核对时禁用相应动作 | B 重连不影响 A 的草稿；一次 Enter 只有一个发送请求 |
| 审批、回答问题 | 会话下 `GET interactions` 和 `POST interactions/{key}/responses`，回答需 approve，异步回答还需 message | 目标会话下读取原请求并向对应 responses 提交 | 只读用户可按权限查看。快捷按钮依据可核实的原生选项生成，旧请求失效 | 用户在 A 打字仍可看见 B 的横幅；终端已答或 epoch 变化后，旧按钮不能提交 |
| 修改标签与手动排序 | `GET/PATCH /preferences` | 目标下 `GET/PATCH /preferences` | 按返回的 scope、writable 和 revision 区分可写、只读与本机偏好；换目标重新核实 | 两页同时修改时处理版本冲突，重连不会用空偏好覆盖服务端记录 |
| 管理常用提示词（拟新增） | `GET/PUT /prompts`，当前本机所有者 | `GET/PUT /prompts`，当前 Web 用户 | 登录成功并具备对应权限后加载，与目标是否在线无关 | 重新登录及换浏览器读回列表，跨设备修改检测版本冲突，其他用户无法读取 |
| 切换模型或权限模式 | 会话下 `GET models`、`GET permission-profiles`、`PATCH settings`，修改需 model | 目标会话下同名接口 | 仅展示原生支持的候选，提交前核验当前会话和可用状态 | 切换会话后旧表单失效，选择权限与选择模型分别按后端契约提交 |
| 永久删除与批量管理 | `DELETE /threads/{ident}` 需 delete；批量生命周期操作逐项执行 | 目标下 `DELETE /threads/{thread_id}`，或经 `POST /batch` 处理同一目标最多 20 项 | 有权且会话状态可核实时才可确认永久删除，运行中或待交互时禁用 | 仅模拟验收。混合资格、部分成功和结果未知逐项展示；不自动再次提交 |
| 核对操作结果 | `GET /operations/{operation_id}` | 目标下 `GET /operations/{operation_id}` 或 `GET /operation-history` | 按原身份和归属查询；目标离线时仍可打开已授权的 Central 日志 | 查询失败仍显示待核对；网络恢复不触发重复写入 |

### 5.3 启动和能力获取

当前 `startApp.ts` 只检查 mode，遇到 404 会使用默认 Local。统一入口先读取同源 `GET /api/deployment`，完成下表的识别后才挂载对应适配器和登录表单。

| 发现结果 | 启动行为与验收 |
| --- | --- |
| JSON 为 `local` + 数字 `1` 或 `central` + 数字 `2` | 选择对应适配器。组件以认证后的权限、目标 grant 和功能契约决定入口；`stage` 仅供诊断 |
| 超时、网络中断或 502/503/504 | 保持启动重连提示，退避重读同一发现地址。取得有效响应后清除提示，再进入对应登录流程 |
| 404 | 先以同源、无凭据的 `GET /api/v2/deployment` 核实 Central；有效的 central/2 可继续启动。只有该路径也为 404 且页面未识别为 Central 时，才进入下述旧版 Local 检查。探测遇到网关故障沿用退避重试 |
| 旧版 Local 检查 | 以引入双模式前的 `3184900^` 为夹具。同源、无凭据 GET 探测须同时满足以下条件。`/api/health` 返回 `service=codex-rc, status=ok`，`/api/v1/auth/session` 返回 `authenticated=false` 且 authMode 为 token 或 ssh。两个响应均须为 200 JSON |
| 未知组合、缺字段、HTML 代替 JSON 或旧版特征不匹配 | 提示“无法识别部署或 API 版本不兼容”，提供重新检测。验证过程中不提交登录凭据或业务写请求 |

认证后，v1 使用身份 permissions 与 `capabilities`，v2 使用当前用户、目标授权字段及已核实的接口能力。无法核实的动态能力隐藏。若第 4.5 节确认摘要契约有缺口，仅在对应已认证读取边界补充，并更新该版本 OpenAPI、生成类型及测试。

## 6. 公共页面与交互设计

### 6.1 统一应用壳

- 同一套标题栏、侧边栏、用户头像菜单、主题、视口处理、错误/重连通知、移动端导航。
- Local 登录后直接进入本机会话列表。Central 首页分别读取授权设备清单和各在线目标的会话目录，按下表决定主操作。
- Central 的运行环境页、用户管理页只在相应能力下出现。用户头像内统一资料、退出、按支持能力的密码/设备管理，不重复摆放按钮。
- 身份确认使用独立对话框，不遮挡正常聊天、不改变页面高度；账号权限变化关闭不再有权限的页面、清理对应状态。

| Central 已核实的状态 | 页面反馈与操作 |
| --- | --- |
| 设备清单尚在读取或读取失败 | 显示加载或“设备列表暂不可用”，允许重试。此时不显示首次登记引导 |
| 设备清单成功且为空 | 显示“添加设备”，由用户登记并验证自己的 SSH 环境 |
| 设备已登记但离线、连接中、失败或无管理授权 | 展示真实设备和状态。可管理的离线设备提供“连接设备”，连接中显示进度，失败可重试，受限设备只显示获准信息 |
| 在线目标的目录读取成功且无会话 | 默认视图显示“暂无会话”，可创建时提供创建入口。有搜索或筛选时显示“没有匹配的会话”，可清除条件 |
| 同时有成功与失败的目标，或整次目录读取失败 | 按目标保留有权读取的成功结果，失败目标显示“会话暂不可用”和重试。全失败时显示读取错误。设备存在与否始终以授权设备清单为准 |

### 6.2 会话目录、聊天和工具栏

- 一样的列表密度、行尾菜单、选中背景、红点/蓝点、标签、时间、分割线和批量模式；不为 Central 使用另一份列表模板。
- 平铺默认，目录归组按完整路径；Central 可筛选环境，同路径不同环境不合并。全局时间排序首先作用于分组，再在组内排序，会话无待交互不无故跳动。
- 同一 transcript/turn 呈现模型：默认最近最多 30 条文字，向上分页保持阅读位置，执行记录不默认加载，展开后有分页/收起，消息显示原生时间戳。
- 同一发送/停止组件，运行中仍叫“发送”，停止在左，发送在右，手机极窄时整组换行而不拆开。保持历史输入、粘贴/剪切、图片、队列、常用提示词和输入法。
- 模型/额度一行优先；窄屏按现有需求折叠或两行展示。用量按环境或账号标识节流刷新（现有 30 秒缓存基线），不因轮询闪烁、跳动聊天布局。
- 共用输入框正上方的浮动交互横幅区域，未打开聊天时在可见区域底部显示，通知不抢占输入焦点；明确来源：会话名称及 Central 目标环境。原生批准/拒绝及问答选项、上下键/Enter 保留校验和人工操作，不自动发送审批。
- 同一批量管理面板，Central 的跨环境操作限制由能力和适配器显式显示/校验；不因统一 UI 自动扩大会话删除范围。

### 6.3 状态与数据迁移

- 共享无身份敏感性的外观偏好（主题、侧栏展开等），经过版本化迁移；账号、设备、目标偏好保留原作用域。
- 现有 Local 和 Central 偏好通过适配器读取原数据格式，必要时一次性迁移到统一前端形态，保留回退所需旧记录；不读取不必要的历史数据。不将用户实际工作目录、聊天内容、草稿、密码、SSH 私钥写入浏览器持久存储。
- 原有阅读位置、手动排序、置顶、已读、标签、目录折叠、通知静音不得被统一架构覆盖为默认值。不同模式之间不直接混合具有身份含义的偏好。
- 外观、输入及会话偏好的 schema 迁移独立于后端数据库迁移。常用提示词新增独立的账号级存储，通过增量迁移初始化空库并验证已有配置和凭据兼容性。

### 6.4 常用提示词的服务端保存与跨设备同步

常用提示词由用户主动收藏，适合跟随 RC 登录账号。现有 Local 和 Central 的 `templates` 都是页面内存中的数组，刷新或卸载后可能丢失。服务端持久化后，手机、电脑、不同浏览器及重新登录均可访问同一份个人收藏。

#### 归属和存储

| 模式 | 保存位置和用户隔离 |
| --- | --- |
| Local | 当前 Local RC 实例的私有 SQLite 数据库。使用服务器核实的稳定本机所有者作用域；用户重新登录、改变密码或更换浏览器设备后仍能读取。对不同认证主体隔离，旧 token 配对的非所有者设备保留现有临时提示词能力 |
| Central | Central RC 服务端的私有 SQLite 数据库，按真实 Web 用户 ID、个人工作区隔离。同一账号管理的多个 SSH 环境共享一份常用提示词；平台管理员也只能通过自身账号的接口访问自己的收藏 |

提示词服务独立于现有会话标签偏好。服务端从当前认证身份确定归属；数据库使用独立记录和 revision。Central 的 SSH 环境尚未登记或已离线时，个人提示词仍可通过账号入口读取和管理。数据保存于 RC 服务端。账号停用时禁止访问，设备撤销后该设备失去访问权限。使用私有数据库目录和已有备份机制，提示词正文不写入日志、遥测或测试数据。仅保存用户明确收藏的文本。

#### 页面行为与拟新增 API

- 登录成功且完成必要的密码修改后，初始化个人提示词 Store 并自动读取。切换聊天或目标继续使用该 Store，退出或更换身份清除内存数据并丢弃旧身份的迟到响应。
- 保留输入框下方的提示词弹窗、点击直接发送、添加、移除与清空按钮。将已有列表通过明确的保存动作更新到服务端，保存成功后更新显示。首次加载和后台刷新仅更新列表；发送继续由用户点击某条提示词触发，并使用当前会话原有的授权及发送流程。
- 第一阶段保留每人最多 20 条、每条去除首尾空白后 1–2000 字、内容去重的约束。在服务端也校验数量、文本长度和数据类型，前端继续提供对应反馈。
- 两种模式各自新增账号级 `GET /api/v1/prompts` 或 `GET /api/v2/prompts`，返回 `{revision, items}`，其中 items 为有序文本数组。对应 `PUT` 提交已知 revision 和完整列表，在事务内进行 CAS 更新并返回新版本。通过公共提示词端口适配两个版本，所有 API 仍按当前账号认证和权限处理。
- 登录后的读取失败显示“提示词暂不可用”，支持重试。已有有效快照可保留为当前身份的暂存显示；编辑需要可核实版本，避免以初始空数组覆盖服务端。冲突时刷新最新版本并保留本次编辑意图供用户核对；响应丢失时重读确认保存结果。同一身份在打开弹窗及恢复网络时刷新，避免跨端旧数据覆盖。
- 现有版本未保存提示词列表，升级不自动从聊天历史或草稿生成收藏。新存储迁移只初始化数据结构。

#### 验收条件

- 新增两条提示词，刷新页面、退出重新登录、改变密码并在另一浏览器登录后内容及顺序保持一致。
- 两个 Central 用户的列表隔离。一个用户切换 SSH 目标、断开目标全部连接或更换 Codex 账号后仍能读取自己的收藏。
- 两设备同时更新、删除或清空时执行版本校验。模拟读取错误、保存响应丢失、重连、账号切换和迟到响应，已有记录保持一致。
- 保存、读取和同步过程零 Codex 消息提交；用户明确点击某条提示词时只向当前获准会话发送一次。只读身份、撤权设备和其他用户的请求仍受服务端授权约束。

实现分配到 U3 的账号级偏好同步（存储、契约、Store 与冲突处理），U4 将共用输入组件接入服务端收藏，完成直接发送和跨浏览器验收。

## 7. 分阶段实施计划

采用先建立边界、再逐步迁移、最后统一入口和删除旧代码的路线。避免一次性切换全部操作导致无法定位问题。所有阶段均以合成 App Server 和隔离浏览器夹具验收；真实永久删除仍只模拟。每阶段完成后更新实施记录、提交并推送，再开始下一阶段。

| 阶段 | 开发内容 | 进入下一阶段的验收条件 |
| --- | --- | --- |
| U0：基线与夹具 | 核对源码与 OpenAPI，补齐动作矩阵，记录旧入口、桌面/手机截图与基准性能。准备同 ID 双目标、分页之外的待办及旧版 Local 夹具。 | 既有套件通过；记录哪些数据源能独立发现待办、哪些需要扩展；旧版本可回退，新增场景标明待验项。 |
| U1：身份与数据契约 | 定义身份实例、持久环境引用、在线会话键、操作核对引用，以及设备和目录各自的状态。为 U2 实际用到的接口定义领域类型。 | 纯函数与类型测试区分同 ID、同设备换账号、同账号换 epoch；失效事件只影响相应目标；区分能力隐藏与临时禁用。 |
| U2：首个双模式共用页面 | 在隔离开发入口挂载最小 RcApp。通过两个适配器跑通“登录 → 会话列表 → 最近消息”；接入一个 WS 所有者及待办索引的只读契约。 | 使用两套 wire 夹具驱动同一页面。部署兼容分支与设备空态通过；能发现列表外的已授权待办；浏览历史零恢复、零会话写入。 |
| U3：目录、选择与偏好 | 在共用页面接入分组、筛选、稳定排序、分页、批量选择及 CAS 偏好同步。新增账号级常用提示词存储、双模式契约及公共 Store。 | 两种模式桌面/手机列表通过；重连同一账号可读回标签与排序，换账号隔离；单目标失败不清空其他目标，搜索不清除待办；提示词登录加载、身份隔离和版本冲突测试通过。 |
| U4：消息输入与发送 | 扩展现有只读聊天，接入分页、执行记录、滚动锚点、输入法、图片、服务端常用提示词、队列以及发送、停止与结果核对。 | 最近消息、分页定位、手机输入和队列快照通过；一次发送只有一次写入和一条最终回显；模拟响应丢失后按原 ID 查证；提示词跨设备保存与手动直接发送通过。 |
| U5a：审批与状态栏 | 接入索引驱动的横幅、原生请求详情、快捷操作、问答及模型、权限、额度。 | 通过第 8.2 节跨会话场景，覆盖在别处打字、终端先答、重复点击、旧 epoch；权限及用量按目标更新。 |
| U5b：会话管理与批量 | 接入已授权目录选择、新建、恢复、重命名、归档、删除、批量结果与操作历史；逐动作核对资格。 | 两模式都能选择工作目录；Central 只对指定设备提交。覆盖部分成功、结果未知、受限操作和原有高级功能；永久删除只模拟。 |
| U6：默认入口切换 | 完成 U2 应用壳的账号、导航、主题及模式专属功能。挂载 Central 环境和平台用户页，并将双模式开发默认入口切到共用页面。 | 账号切换、撤权、重连、Web 身份确认、SSH 登记及凭据记忆通过；Local 无专属模块请求；同一入口切换和回退均无重复监听或操作。 |
| U7：收口、清理与候选发布 | 删除已被公共模块替代的旧根页面、重复同步和代码；清理死 CSS/过期文档，复核 API 契约和选择方式；完整回归、真实授权只读验证、独立安装/构建。 | 只有一个会话工作台根入口，不存在两套页面业务实现；两个模式使用同一公共组件和 Store；全量测试、构建和回退验证通过后提交候选。 |

### 7.1 现有模块迁移去向

| 原模块 | 迁移去向 / 保留策略 | 阶段 |
| --- | --- | --- |
| `types.ts`、`centralScope.ts` 中的领域类型和作用域 | 拆分为 `domain/` 与对应 Adapter 的 Wire mapping；优先复用现有 Central 多目标设计 | U1–U2 |
| `api.ts`、两个 generated API 文件 | U2 接入部署识别和读取，U4–U5b 随实际操作迁移写请求与结果核对；生成文件继续作为各自 wire 契约 | U2–U5b |
| `sessionCatalog.ts`、`centralCatalog.ts`、`sessionGroups.ts`、`SessionRow.vue` | 收口到公共 Catalog Store、统一会话行与分组；`sessionSorting.ts` 作为共同纯函数基线 | U3 |
| `preferencesSync.ts`、`centralPreferences.ts`、`preferences.ts` | 公共偏好模型、CAS 同步及作用域缓存；保留 v1/v2 各自数据读写格式 | U3 |
| `ComposerInput.vue` 及两工作台的 templates 状态 | 新建账号级提示词 Store 与服务端存储，复用已有提示词弹窗和发送事件 | U3–U4 |
| `App.vue` 的聊天逻辑、`CentralSessions.vue` 的聊天逻辑、`CentralControls.vue` | U2 接入最近消息，U4 完成公共 ChatView、Transcript Store、Composer 和写操作；保留稳定组件接口 | U2、U4 |
| `InteractionPanel.vue`、`CentralInteractions.vue`、`PendingCard.vue` | U2 接入独立待办索引，U5a 接入人工决定与公共 InteractionCenter，复用 `InteractionOptions.vue` | U2、U5a |
| `StatusBar.vue`、`CentralStatusBar.vue`、`CentralSettings.vue`、额度详情 | 公共状态栏和目标作用域 Usage Store，按模型/用量接口能力渲染 | U5a |
| `LifecycleDialog.vue`、`CentralLifecycle.vue`、`CentralBatch.vue`、`threadLifecycle.ts` | 一套生命周期对话框、资格纯函数、批量与结果核对；本模式执行由 Adapter 负责 | U5b |
| `OperationsPanel.vue`、`CentralOperationHistory.vue`、两模式通知面板 | 通知按 U5a 合并，操作历史按 U5b 合并；v1 按实际可查询范围展示 | U5a–U5b |
| `App.vue`、`CentralApp.vue`、`ToolRail.vue`、`startApp.ts` | U2 提供最小共用入口，U6 切换默认入口，U7 在回退验证通过后清理旧根页面 | U2、U6–U7 |
| `EnvironmentEnrollment.vue`、`EnvironmentConnection.vue`、`CentralIdentityDialog.vue` | 保留为能力驱动的专属工作流，接入统一 Environment/Auth Port；不在 Local 挂载 | U6 |
| `AccountMenu.vue`、`AccountProfile.vue`、`RememberLogin.vue`、`PasswordChangeForm.vue` | 公共账号基础控件；根据真实认证能力显示差异字段 | U6 |
| `style.css`、`theme.css`、`workspace-ui.css` | 保持现有主题与公共样式；按迁移顺序清理不可达规则，而非先重写全部 CSS | U7 |

阶段内的实际改名和物理路径移动以清晰、最少破坏为原则；只要语义边界和复用目标达成，不强制为了目录排列移动已经稳定的组件。

### 7.2 每阶段开发检查清单

- 先新增或调整对应回归测试，确认至少一项测试可覆盖本阶段实际差异。
- 优先迁移可独立验证的读取和公共纯逻辑；只有现有写操作安全约束能一一对应时才迁移执行入口。
- 每个浏览器工作台实例仅由当前入口持有 WS、重连定时器及全局快捷键。各功能分别持有可取消的读取；切换入口先卸载并解除监听，已提交的写操作交给原 ID 核对。在夹具中计数活跃订阅和请求，重复挂载后仍是一个订阅、一次按键最多一个动作。
- Review 新模块不直接 import 另一部署的生成 API 类型；所有原生 ID 和作用域参数不被错误转换。
- 以合成测试验证不支持/无权能力不显示且不发请求，包括隐藏控件的快捷键。拒绝未知模式或未知能力时安全降级。
- 运行 Ruff/Python 综合测试（如后端有变化）、TS 类型检查、Prettier、生产构建、适用的浏览器回归；API 变化必须重新生成契约并检查 CI。
- 记录实际通过的测试数量、未验收边界、Git commit 和下一阶段工作。不得将未实际运行的长稳、真机或真实写入描述为已通过。

## 8. 测试设计与商用验收标准

### 8.1 共享契约测试

建立以同一合成领域场景驱动两个 Adapter 的测试套件，不再维护两组彼此漂移的测试期望；各 wire fixture 单独构造，覆盖：

- 两目标提供相同 threadId、turnId、request key 和目录名；选择、发送、审批、详情、缓存、游标均精确路由。
- Local 唯一目标的内部键不进入 HTTP v1 URL；Central 目标 API 路径保持服务器返回的目标 ID。
- 目标连接代次变动、浏览器断线、身份切换、过期 Cookie、撤权、首登密码修改、近期 Web 身份验证。
- 不支持功能/只读角色、原生数据缺字段、空目录、持续账号更新、目录与活跃会话变动；不能把 unknown 当 success。
- 请求中途取消、旧响应乱序、操作确认丢失、重复提交、终端先处理审批、任务已结束等。
- 加密 SSH 密码、私钥及 Web 密码不出现在前端持久状态、网络读取响应、缓存或日志；仅明确用户操作可以使用授权凭据。
- 原生危险操作测试继续采用纯合成/模拟夹具，端口冲突明确报错，不停止共享后台。

### 8.2 贯穿迁移的跨会话验收

使用合成 Central 用户及其已授权设备 A、B。两设备返回相同 threadId、turnId 和请求键，以不同内容标识归属。Local 对应场景使用同一环境内的两个不同会话，另测唯一内部环境 ID 不进入 v1 请求。以下均为实施期验收项。

| 阶段 | 用户操作与故障注入 | 可观察结果 |
| --- | --- | --- |
| U2–U3 | 选中 A，搜索只命中 A；令 B 的待办分别落在搜索范围外及目录下一页。另以无权访问的目标作对照 | 索引发现 B，当前查询和页码不变，无权目标零摘要、零详情请求。断开 B 只改变 B 的设备或目录状态 |
| U4 | 在 A 输入尚未发送的文字；另一次已发送操作模拟后端已接收、浏览器丢失响应 | 当前草稿、选区和阅读位置保留；结果未知的操作使用原 ID 核对；记录每个会话写请求的目标、次数与最终回显 |
| U5a | A 的编辑器仍有焦点时让 B 弹出审批。分支一点击横幅同意，分支二由终端先回答，分支三保留旧横幅并让 B 换 epoch 后重用相同请求键 | 横幅标出 B 和会话名，出现时输入焦点仍在 A。分支一只有一次指向 B 原请求的写入；分支二同步清除待办；分支三旧决定失效，只能对重新核验的新请求手动决定。A 的草稿一直保留 |
| U5b–U7 | 同一用户重连 B，分别模拟更换目标 Codex 账号、切换 Web 用户和撤销 B 的授权，最后演练默认入口回退 | 原 Codex 账号按 scope 恢复偏好，更换 Codex 账号则重读其偏好。换代后旧游标及未提交的页面动作失效。换 Web 用户或撤权后清除原身份或目标的可见数据。回退不重放未决操作；永久删除只模拟 |

### 8.3 浏览器场景矩阵

| 维度 | 必须覆盖 |
| --- | --- |
| 部署 | Local / Central，两套真实 Wire fixture、同一公共 UI 测试 |
| 浏览器 | Chromium、Firefox、WebKit |
| 屏幕 | 320px/390px 手机、768px 平板、1024px/1440px 桌面 |
| 外观 | 深色、浅色；检查对比度、按钮对齐、无横向溢出；窄屏软键盘视口 |
| 导航 | 同一菜单与对话组件，按能力隐藏；键盘/触摸可用；焦点恢复 |
| 会话 | 请求红点、通知横幅、复制会话 ID、加载/恢复、滚动位置、排序、标签及批量 |
| 操作 | 发送/中断、人工审批、问题交互、模型/权限、队列图片、未知结果核对、模拟删除 |
| 身份/环境 | Local SSH-only/账号/旧模式兼容、Central Web 用户隔离及 SSH 环境登记/验证/记忆密码 |
| 网络 | 断线、502/读取失败、重连成功自动清除异常提示；不重复已提交操作 |

已有 `frontend/tests/interaction.mjs` 是全量合成回归基础。重构时将其整理成独立的共用场景、模式相关 fixture 和少量模式专用测试，保持所有旧用例的覆盖意图；不以删除原断言换取测试通过。

### 8.4 性能、维护质量与发布门槛

| 指标 | 验收目标 |
| --- | --- |
| UI 代码复用 | 同一会话工作台组件只有一套实现；两模式共享主要 Store、目录、聊天、输入、审批和状态栏 |
| 类型与复杂度 | 公共组件不含版本路径；每个适配器仅维护一种 Wire 契约；新增功能不需复制两个页面 |
| 网络 | 未启用功能不发请求；默认最多 30 条文字、按需加载执行记录；事件合并/分页不引入全量刷新 |
| 浏览器渲染 | 当前代表性 fixture 下性能不低于 U0 基线；320px 关键操作无横向溢出；长历史虚拟化仍有效 |
| 构建 | 记录新旧产物大小和压缩体积，避免重复打包页面逻辑；按实际测量结果确认回归，不虚构百分比 |
| 安全 | 所有现有身份、授权、目标/Socket 限制、认证凭证、确认、操作幂等测试继续通过 |
| 版本 | 统一实现完成后做独立候选构建、用户服务安装演练、真实只读联调，以及按实际完整时间窗判断 24/72h 长稳；未完成不能标为稳定版 |

重点不是单纯减少 Vue 文件或行数，而是消除高层业务双实现，并保证任何公共 UI 修改在两种部署中按真实能力自动生效。最终删除旧工作台时，API 版本、现有收藏/偏好、登录配置和 SSH 加密凭据保持兼容。

## 9. 迁移风险与回退

| 风险 | 应对 |
| --- | --- |
| 同名/同 ID 会话混淆 | 公共 store 采用完整 SessionRef、身份/代次保护；跨目标测试先行 |
| 旧 UI 功能遗漏 | U0 功能矩阵冻结，U3–U6 按领域对照验收；共用组件不强行减少已有功能 |
| v1/v2 操作幂等语义不同 | 统一 OperationResult 只做展示归一；写请求和结果核对分别适配，不抹平后端差异 |
| 认证或权限边界退化 | Auth Ports、目标限制、近期确认保持原有后端策略；能力未确认默认隐藏，不自动打开 |
| 大规模迁移影响当前服务 | 逐步接入，测试环境与实际进程分离；新 UI 初期使用明确开发验证入口；失败恢复上一已验收构建 |
| 前端存储迁移破坏偏好 | 版本化、作用域化迁移，保留旧记录直到验收，失败不覆盖；不持久保存敏感数据 |
| 回退时缓存旧资源 | 继续使用指纹静态资源、no-store HTML/API、现有启动重连；不得自动退回错误部署模式 |

回退只切换 RC 前端/发布版本，不主动停止 Codex 共享 Daemon、不重放写操作、不修改原生会话历史。若涉及生产后端/数据库变化，另行验证兼容性和私有备份，不擅自还原真实数据。旧入口在阶段过渡期间存在仅为安全回退，不是长期并行维护目标。

## 10. 最终交付清单

1. 一套应用入口、共同会话工作台和类型化公共领域 Store。
2. 两套仅负责模式差异的 API 适配器，以及真实 capability 注册表。
3. Local/Central 实际功能对照矩阵、共享契约测试和公共浏览器场景。
4. 更新后的 README、架构图、接口差异说明、实施记录与已验收候选版本。
5. 清理被替代的组件、重复操作逻辑、过期样式和重复测试，保留确有必要的模式专属功能。
6. 保留 Local 6201、Central 6202 和现有 FRP/LAN 访问方式，确保真实活动会话不受开发验收影响。

**实施顺序为 U0 → U1 → U2 → U3 → U4 → U5a → U5b → U6 → U7。** U2 交付双模式共用的只读验证入口，U6 切换开发默认入口，U7 完成回退验证和候选发布。


<a id="handoff"></a>

## 11. 后续工作交接与执行安排（2026-12-04）

本节供下一次开发会话直接接续实施，也是 U5b–U7 的剩余工作清单。原设计与安全约束仍然有效；本节描述的是交接时点已经验证的状态、任务依赖和完成标准，并不将计划中的功能标记为已实现。后续每个子阶段完成后在 [阶段验证记录](frontend-unification-progress.md) 更新结论、证据、提交及下一项任务，不重复实施已经验收的功能。

### 11.1 当前基线、进度与交接入口

| 阶段 | 交接状态 | 后续处理 |
| --- | --- | --- |
| U0–U3 | 主体完成，公共领域契约、双模式读取适配、会话目录及共享偏好已在隔离入口验证 | 保留已有测试，U6 进行旧功能对照及界面偏好迁移验收 |
| U4 | 主体完成，最近消息分页、执行记录按需读取、输入历史、独立草稿、发送/停止、图片、队列和操作核对已迁移 | 在 U5b 继续复用操作生命周期和原生作用域；U6 检查所有高级入口 |
| U5a | 主体完成，跨会话审批及问答、模型、Fast、权限、额度、状态栏及运行时间已迁移 | 自动交互模式的用户设置、完整通知入口及应用壳功能在 U6 补齐 |
| U5b | U5b.1–U5b.5 已通过合成验收 | 会话管理、历史搜索、详情及操作核对已接入双模式统一预览 |
| U6 | 用户确认 Local `7002` 上的 `6fdc465` 界面为基准 | 优先用这版的组件和样式接入 Central `7003`，完成桌面、窄屏和交互回归后发布 |
| U7 | U7.1–U7.5 合成验收及候选交付完成 | 候选代码 `41b6cfc`，正式发布执行第 11.5 节 |
| 正式发布 | 未通过全部门槛 | 候选版本与稳定版本分开，按 11.5 节关闭剩余验收项 |

最初交接代码基线为 `main` 的 `d910010`（长文本输入闪烁修复）；此前 `a18802b` 完成 U5a 模型/权限设置接入，`97572fd` 完成额度缓存，`6b6beca` 完成跨会话人工交互。基线最后一次后端综合验收为 206 项、其中安全专项 16 项单独通过；长文本修复后的 Chromium 正式工作台全量回归、双模式统一入口测试、5 项领域测试、类型检查、格式检查及两种构建通过。不得将这些结果当作尚未构建的最终统一版本测试结论。

`startApp.ts` 查询服务模式后挂载对应控制器。目录、会话行、页面布局、聊天页头、管理菜单及通用交互组件，以用户确认的 Local `6fdc465` 为实现和视觉基准。Central 通过已授权环境的数据适配器读取会话，并在同一侧栏提供环境管理。批量动作、草稿和操作状态仍按模式的认证与授权范围处理。独立验证使用 Local `7002` 和 Central `7003`，发布与回退记录见[阶段验证](frontend-unification-progress.md)。

**接手顺序：**

1. 阅读根目录 `AGENTS.md`、`README.md`、本文第 7–11 节、[阶段验证记录](frontend-unification-progress.md) 的末尾；检查当前分支、`git status --short`、最近提交和远端同步情况。保留用户在此之后的修改。
2. 核对开发环境、现有运行服务及测试基线，只进行必要的只读检查；不读取或打印实际凭据、完整真实会话内容，不重启共享 Codex Daemon。
3. 从下表首个未完成子任务开始，先检查相关源码与两套 OpenAPI 契约，保留已验收的旧行为对照用例。
4. 用隔离候选构建并验收子阶段后，记录结果、提交、推送到现有远端；按已授权的部署流程更新线上 RC 服务并检查接入。直到所有剩余开发阶段完成；遇到回归则先修复当前阶段，未通过不得强行切换入口。

### 11.2 U5b — 会话管理及批量操作（按顺序执行）

| 子任务 / 交付件 | 实施内容与主要代码位置 | 验收门槛 | 状态 |
| --- | --- | --- | --- |
| U5b.1 生命周期领域契约与资格 | 核对 `threadLifecycle.ts`、`LifecycleDialog.vue`、`CentralLifecycle.vue`、`CentralBatch.vue`、`domain/operation.ts`、`adapters/ports.ts`；提取类型化生命周期、目标级目录、动作资格、结果及核对端口；共享 Adapter 作用域边界 | 未授权、运行中、待交互、状态未知及旧连接代次的动作按原资格拒绝；复用现有操作 ID 保护；同原生 ID 跨目标精确区分 | ✅ 合成验收通过 |
| U5b.2 新建与恢复 | 统一已授权工作目录分页选择、显式新建、未加载会话恢复，接入 `SessionWorkspace.vue`；成功后刷新当前目标目录与可用目录，选择新建/恢复的会话 | 两模式选择已校验现有目录；恢复保留原 Thread ID，不自动发起 turn；切换目标或撤权后旧目录和旧操作失效；未知结果不重建会话或重试 | ✅ 合成验收通过 |
| U5b.3 单会话管理 | 统一紧凑浮窗、重命名、归档/取消归档、永久删除；复制原生 ID 与终端恢复命令（复用 `terminalResume.ts` 的参数处理），实际命令仅供用户手动使用 | 桌面与窄屏均可操作；复制不产生 Codex 写入；生命周期后目录、归档视图、选中会话和偏好一致；删除需要独立明确确认，永久删除只模拟 | ✅ 合成验收通过 |
| U5b.4 批量管理 | 复用 U3 列表复选框、标签/置顶和范围限制，增加公共生命周期批量操作、确认及逐项结果；复用 `commandStore.ts` 原则并适配目标级/尚无 Thread ID 的操作 | 默认不选中会话；选择绑定已授权单环境；处理成功、拒绝、跳过、部分成功及结果未知，未知或授权变更停止后续提交；不得自动重试或跨目标级联 | ✅ 合成验收通过 |
| U5b.5 操作历史及功能对照 | 对照 `OperationsPanel.vue`、`CentralOperationHistory.vue` 和旧会话菜单，合并统一操作记录/人工核对；核对历史搜索、子会话/Goal 等旧高级能力是否仍缺失，按实际支持补齐，不扩大权限 | 两模式原有已验收功能矩阵无遗漏；操作归属、已解决/未知记录保持一致；关闭窗口、换会话、重连或刷新不重放写入 | ✅ 合成验收通过 |

先完成 .1 的共用资格和作用域测试，再接入用户界面及明确的手动操作。不要把现有写操作通用化为任意 JSON-RPC、原始终端或任意路径接口；永久删除及其他危险生命周期验收采用合成夹具，不调用真实会话删除。

### 11.3 U6 — 统一应用壳、模式专属能力及入口切换

| 子任务 / 交付件 | 实施内容 | 验收门槛 | 状态 |
| --- | --- | --- | --- |
| U6.1 公共应用壳 | 完善 `app/RcApp.vue`、`ToolRail.vue`、`AccountMenu.vue`、`AccountProfile.vue`、`PasswordChangeForm.vue`、`RememberLogin.vue`；统一桌面/手机导航、账户、登录、退出和密码流程 | Local、Central 登录与强制首登改密、长期登录凭据、退出、身份变化均正确；不同身份的草稿、收藏、操作状态不会混合；不改变现有认证策略 | ✅ 合成验收通过 |
| U6.2 UI 与通知偏好 | 统一主题、侧栏折叠、目录/排序偏好、阅读模式、静音、待处理横幅/会话内交互开关；继承旧工作台响应式布局及长草稿稳定性修复 | 旧偏好按版本/身份迁移；审批横幅不抢输入焦点；320px/390px、软键盘及历史输入场景通过；真实支持的功能才显示 | ✅ 合成验收通过 |
| U6.3 Central 扩展 | 在公共应用壳接入 `EnvironmentEnrollment.vue`、`EnvironmentConnection.vue`、`CentralIdentityDialog.vue`、平台账号/设备管理；复用既有授权和凭据流程 | 首次登录无隐式环境；明确登记、连接、Web 身份确认及已验证凭据记忆正常；撤权、换账号、换 epoch 后数据正确清理；Local 不挂载或请求 Central 专属模块 | ✅ 合成验收通过 |
| U6.4 功能矩阵与切换演练 | 对照旧工作台的会话/历史/高级功能、通知、账户、设备及所有菜单，补齐缺项；完成普通构建与统一入口的隔离验证，演练旧构建回退 | 同一页面由两套 fixture 驱动，每个工作台只持有一个事件订阅；旧操作核对不因入口变化而丢失，不存在双重请求或重复注册监听；未通过不切换 | ✅ 合成验收及隔离回退通过 |
| U6.5 切换开发及线上默认入口 | 在上述验收通过后调整 `startApp.ts` 的正式挂载路径；保留已验证的过渡回退构建，执行双模式上线检查 | 双模式使用同一工作台；公网/LAN 访问正常；旧账号/偏好兼容，原 Codex 会话不中断；回退验证有记录 | 已完成原发布，界面基准按 11.1 节修正 |

### 11.4 U7 — 代码收口、性能、安全维护与候选交付

| 子任务 / 交付件 | 实施内容 | 验收门槛 | 状态 |
| --- | --- | --- | --- |
| U7.1 旧实现清理 | 在 U6 回退演练后删除已无引用的两套根页面、重复 Store/适配和无效样式，保留必要专属能力及已验收回退产物 | 单一工作台入口和同步路径，保留现用 API 及旧数据迁移 | ✅ 合成验收通过 |
| U7.2 契约与数据一致性 | 核对 v1/v2 OpenAPI、生成类型、授权作用域、缓存失效、错误与重连及路径 | 生成契约一致，保持用户、目标和代次隔离，读请求可取消，写请求保持原幂等保护 | ✅ 合成验收通过 |
| U7.3 性能和可维护性 | 以原基线对照长会话、默认 30 条消息、按需活动、草稿输入、设备数量、请求量、前端构建体积及资源占用；清理可重复的测试夹具 | 记录实测数据，代表性负载不劣化；长文本不改变聊天位置、虚拟化和分页仍有效；无虚构优化百分比 | ✅ 合成对照通过 |
| U7.4 安全与完整回归 | 复核认证、授权、秘密隔离、固定 Socket、操作幂等、HTTP/WS 保护及依赖；完整双模式三浏览器矩阵、账户/环境断线恢复及跨目标用例 | 第 8 节全部适用验收项通过；发现的阻断性缺陷修复后复测；永久删除只模拟 | ✅ 三浏览器及安全合成回归通过 |
| U7.5 候选发布 | 独立安装、构建、备份/恢复、升级/回退演练；更新 README、架构图、API 差异、配置、部署说明和变更记录；形成可追溯候选版本及最终验证清单 | 记录版本、提交、构建/安装与回退证据；授权只读联调通过；版本仍标记候选，真实环境及长期验收按下节完成 | ✅ 独立候选与升级回退通过 |

### 11.5 候选版本到正式版本的剩余验收

以下为发布门槛，不等于 U5b–U7 的编码任务。已有阶段和早期候选的验证结果可以作为历史证据，不能替代对最终统一候选的实际验收。参考 [候选验收清单](release-checklist.md)、[中心候选记录](central-m8-candidate.md)、[安全复核](security-review.md)。

| 验收项 | 完成标准与边界 | 交接状态 |
| --- | --- | --- |
| 最终版本浏览器与真机 | Chromium、Firefox、WebKit 全量回归，实际 Android Chrome/iOS Safari 核对布局和键盘；必要的无障碍检查 | 三浏览器合成通过，真机待验 |
| 真实性与授权 | 已授权目标的真实只读联调，冷恢复/归档、结构化问答、模型与原生队列等仍未覆盖的真实扩展写入另行获得隔离测试会话授权；永不要求真实永久删除 | ⬜ 待验/需独立授权 |
| 连接恢复 | 在隔离环境验证 FRP/网络、SSH、WebSocket 断线与恢复，权限撤销、连接代次变化和未决操作不重放 | ⬜ 对最终候选待验 |
| 性能和长稳 | 固定最终候选的提交和构建，完成最终候选实际 72 小时长稳验收，并按适用计划记录 24 小时基准、负载、资源、错误及健康检查；达不到时间/目标则保留未完成状态并记录原因 | ⬜ 对最终候选待验 |
| 安全 | 依据安全复核及商用验收要求完成授权隔离、凭据保护、HTTP/WS 保护、依赖与 ASVS 审查；公网采用可信 HTTPS，私网接入保留明确授权及现有认证保护 | ⬜ 待正式验收 |
| 发布与运维 | 独立安装、升级、备份/恢复与回退实际环境演练，发布说明、版本标签及所有者许可证选择；未获得授权时不迁移真实服务或覆盖配置 | ⬜ 待正式验收 |

所有阻断性门槛关闭并有记录后，才能将候选标记为稳定版本。涉及真实环境写入、正式公网入口/证书迁移、许可证选择等需要所有者明确决策的事项单独列出，不擅自执行；其余授权范围内开发和合成验收继续推进。

### 11.6 每次交接的执行、验证与发布流程

#### 现有开发部署入口（交接时已核对）

当前开发服务由仓库所属的 Linux 用户运行，两个 systemd 用户服务的 WorkingDirectory 都是本仓库。接手会话需在该部署账号的环境中工作，使用 `systemctl --user`，不需要 sudo，也不应新建其他账号或重复安装服务。先用 `systemctl --user show <服务名> -p WorkingDirectory -p ActiveState` 解析实际目录，确认当前仓库和对应工作区一致；如果新会话处于不同主机、不同账号或仅能访问代码的环境，明确记录部署能力缺失，不猜测或索取不必要的凭据。 当前接续开发会话可能以另一 Linux 用户登录同一服务器；同一主机不代表共享用户服务或文件权限。新账号在自己的仓库执行开发、隔离构建、验证、提交及推送；由现有部署账号在其工作目录拉取并核验指定已通过验收的提交后执行发布。除非所有者明确授权且已有受控的发布入口，不扩大目录权限、不转移凭据、不使用其他账号的 systemd 用户总线。开发已验收与线上已发布分别记录，部署能力不足时不得把前者误标为后者。

| 项目 | 当前开发部署 |
| --- | --- |
| 工作目录 | 两服务返回的 WorkingDirectory（仓库根目录，包含 `AGENTS.md`） |
| Python / CLI 入口 | 根目录 `.venv/bin/python` / `scripts/codex-rc`；保留现有服务启动配置 |
| 共享前端发布目录 | 仓库根目录下 `frontend/dist` |
| Local | `codex-rc-dev.service`，6201，`/api/v1/health/ready` |
| Central | `codex-rc-central-dev.service`，6202，`/api/v2/health/ready` |

上述为当前交接的开发服务，不是独立安装流程中的 `codex-rc.service` / `codex-rc-central.service`。生产构建先在隔离候选中通过验收，然后将候选的指纹静态资源和其他文件更新到共享发布目录，最后原子替换 `index.html`；保留旧指纹资源，避免正在使用旧页面的浏览器请求失败。仅静态更新不重启服务；若后端变更需要加载新代码，则只重启对应的 RC 用户服务（`systemctl --user restart codex-rc-dev.service` 或 `systemctl --user restart codex-rc-central-dev.service`），等待 readiness 后核对两种模式本机及现有授权入口。禁止重启共享 Codex Daemon、修改现有 FRP 配置或擅自迁移到其他部署账号。

#### 本轮独立验证部署

维护者已明确指定当前账号独立部署。后续阶段在该账号中按已提交源码更新 `codex-rc.service`（Local `7002`）及 `codex-rc-central.service`（Central `7003`），使用模式独立的发布指针、私有配置和备份。发布命令继承相应模式私有 `service.env` 中的应用端口，以便更新后健康探测命中正确服务。`codex-rc-frpc.service` 使用工作区上一级的独立 `.frpc.toml`，两条代理使用该账号的名称前缀，映射本机和公网相同的端口。每次发布后使用部署 CA 验证回环、LAN 和 FRP 的 HTTPS readiness 与首页构建。原开发部署继续由原账号维护。

#### 子阶段执行清单

- **开始前**：确认当前 HEAD、远端分支、未提交修改、候选/正式入口状态和目标子任务；不要覆盖他人的更改。
- **开发与构建**：先添加足以复现目标问题的合成测试。普通产物与统一预览产物使用分别隔离的候选目录，从当前提交及本阶段修改构建；未验收时不直接覆盖线上 `frontend/dist`。不提交构建产物、私有数据、秘密和个人路径。
- **验证**：下列为现有工具链核对清单，按实际改动范围执行。预览测试仅对设置了相应构建选项的隔离产物执行；普通工作台测试对应普通构建。U6 切换以后调整夹具与入口选择，保持原覆盖意图。

| 验证对象 | 当前命令或方法 |
| --- | --- |
| Python 与静态检查 | `PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -q`；`.venv/bin/ruff check backend tests`；`.venv/bin/ruff format --check backend tests` |
| API 变更 | `PYTHONPATH=backend .venv/bin/python -B scripts/export-openapi.py`；`npm --prefix frontend run api:generate`；检查生成差异 |
| 前端通用检查 | `npm --prefix frontend run typecheck`；`npm --prefix frontend run format:check`；`npm --prefix frontend run test:domain` |
| 统一默认入口 | 隔离运行 `npm --prefix frontend run build` 和 `npm --prefix frontend run test:browser`。U7.4 完成统一入口的 Chromium、Firefox 及 WebKit 全量矩阵 |
| 原入口回退验证 | 使用归档发布产物，设置 `CODEX_RC_LEGACY_DIST` 后运行 `npm --prefix frontend run test:legacy`。U6.5 过渡重建路径见 `6121013` |
| 发布后健康 | 使用配置中的可信入口核对 Local `/api/v1/health/ready`、Central `/api/v2/health/ready`，本机和已授权公网/LAN 的首页与验收构建相符；不向公网未加密 HTTP 提交认证凭据 |

- **提交与发布**：确认测试通过后更新本文状态及阶段记录，审查 diff，提交并推送。按既有部署授权发布经过验收的构建；仅静态变更不重启后端，必要时只重启实际受影响的 RC 服务，绝不重启共享 Codex Daemon。回退使用上一个已验收版本及静态资源，后端/数据库变化先核对兼容性和私有备份；保留未决操作 ID，禁止重放。
- **结束时**：记录子任务、验证结论、实际失败/未运行项目及原因、commit、远端推送结果、线上版本及健康、回退点和下一子任务。对于长稳记录开始/结束时刻和实际持续时间，未结束的测试明确标记进行中。

后续阶段记录可按以下交接格式追加到进度文档，不需要另建重复的计划文件：

| 字段 | 交接记录 |
| --- | --- |
| 当前阶段 / 子任务 | 如 U5b.1；注明完成、进行中或待验 |
| 变更与兼容边界 | 主要文件、契约变化及不应改变的行为 |
| 证据 | 实际执行的测试、通过数、失败和未运行原因 |
| 版本及部署 | 提交、推送、当前已验收构建、健康及回退点 |
| 剩余事项 | 未关闭的验收、阻碍与所需授权（如有） |
| 下一步 | 指明下一子任务及前置条件，接续执行 |

**Central 已按用户确认的 Local 界面基准发布，开发候选验证完成。待处理请求分窗已实现。正式发布接续第 11.5 节。**

### 11.7 后续体验改进

<a id="pending-request-windows"></a>

#### 多个待处理请求分窗展示（已实施）

当同时有多条人工审批或结构化问答时，每个请求显示在自己的弹窗中。多个弹窗可叠放或适度错开，用户可在弹窗中直接处理请求，省去先进入会话或列表详情的步骤。请求确认已解决或被取消后，只关闭对应的弹窗，其余请求保留，下一张可继续处理。

- Local 和 Central 共用展示。弹窗标明所属会话，Central 同时标明运行环境。窗口及草稿状态按授权环境、连接代次、原始会话 ID 和请求键隔离。
- 待办索引仍负责请求生命周期。手动收起窗口、请求结果未知或连接中断时保留待处理状态；其他客户端确认完成后同步关闭对应窗口。保留已有会话内处理选项和明确提交规则。
- 合成验收覆盖同一会话和跨会话同时待处理、相同请求键跨环境、逐个提交及在其他客户端完成、重连后恢复、桌面及 320px/390px 移动布局。新弹窗不抢走正在使用的输入焦点，快捷键仅作用于当前明确聚焦的请求。

#### Local 和 Central 共用 HTTPS 入口

独立部署把两个工作台接到 `7002`。首页直接使用 Central 登录，模式切换入口位于登录后的工作台。会话列表顶部、手机聊天页和账户菜单均支持双向切换。共享登录需要部署人员显式绑定一个 Central 账户 ID，接口和事件流每次核验该设备的 Central 会话状态。Local 的会话允许列表、操作保护、HTTP/WSS 版本及单模式启动方式继续支持。共享端口分开注册两个工作台的浏览器推送。
