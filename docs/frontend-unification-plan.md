# Codex RC 前端统一架构重构设计与实施计划

- 文档版本：v1.0（设计评审稿）
- 基线：`b297f79`，1.0.0-rc.5 双模式候选验证版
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
| 通用底层 | `api.ts`、`style.css`、`theme.css`、`workspace-ui.css`、`sessionSorting.ts`、`sessionTags.ts` 等 | 已共享，应继续重用 |

问题不是使用了两个构建，而是高层工作台、业务状态机和数据投影仍有两套代码。仅抽取 CSS 或在两套页面上同步修改不能解决问题。

### 2.3 API 和实时数据差异（必须由适配层处理）

以下由 `docs/api-v1.json`、`docs/api-v2.json`、`backend/codex_rc/web.py` 和 `backend/codex_rc/central/` 核对。路径省略前缀时分别为 v1、v2；Central 的目标会话接口包含 `/targets/{target_id}`。

| 领域 | Local v1 | Central v2 | 统一处理 |
| --- | --- | --- | --- |
| 登录身份 | `auth/session` 返回 Linux/Web 身份、认证模式、设备、permissions/role | `auth/session` 返回 Web 用户、workspace、deviceId、needsConfirmation | 适配为登录身份及功能权限，原始身份不可混淆 |
| 运行环境 | 固定本机，无 SSH 环境目录 | `targets`、SSH 登记/连接/凭据、用户授权 | Local 内部合成一个只用于前端路由的本机环境；Central 使用真实 targetId |
| 目录与搜索 | `state` 活动快照 + `saved-threads` 历史目录；`threads?kind=archived` 归档 | `threads` 聚合、目标 `threads` 目录页 | 公共目录 Store 合并、去重、分页、筛选与排序 |
| 实时事件 | `/api/v1/events`，schemaVersion=1 的状态/事件，必要时重新读快照 | `/api/v2/events`，targets.changed 及目标 epoch/revision 等版本 | 对应订阅适配器，统一输出作用域化通知/失效信号 |
| 会话详情 | `threads/{id}` 详情、`transcript` | 目标 `threads/{id}/control`、`details`、`transcript` | 统一详情模型；历史只读与原生执行状态分开 |
| 历史/分页 | 带游标的 transcript/turn/items/activity | 目标、thread、epoch 绑定的 transcript/activity/items | 游标不解析、不跨目标或查询使用 |
| 消息和中断 | messages/interrupt/resume，公共 api.ts 管理 v1 操作 ID/结果 | 目标 messages/interrupt/resume，显式 operationId、epoch/Turn 校验及操作日志 | 统一发送/停止 UI；各适配器保留原生安全请求体与确认语义 |
| 人工交互 | interactions、responses，按 thread 和原生请求定位 | 目标 interactions、responses，附目标和连接代次 | 一个独立 Pending Store，人工确认、事件完成、并发/过期检测一致 |
| 新建和生命周期 | threads POST、PATCH/DELETE、archive/unarchive | 目标 threads POST、rename/archive/unarchive/DELETE | 公共对话框与资格规则；目标目录选择仅在 Central 显示 |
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
- **先适配、再迁移页面、最后删除旧实现**：读接口、写操作和安全关键生命周期分别迁移。完成双模式验收前保留旧入口用于回退。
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
type EnvironmentScope = {
  environmentId: string
  connectionEpoch: string
}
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

- 所有会话、草稿、选中、图片、交互请求、分页、订阅和未决操作至少以身份代次 + 环境 + 连接代次 + Thread ID 定位；操作再包含相应 operationId / requestKey / expectedTurnId。
- 不能以裸 Thread ID、会话标题、工作目录、显示名称作为跨环境的唯一键。
- 区分持久环境引用与在线会话引用。离线操作历史、环境管理等不需要在线 epoch 的合法接口使用身份/环境或已有操作记录的专门引用，不能为离线目标伪造连接代次；要求活动会话的端口只能收到真实已核验的 SessionRef。
- 同一目标重新连接后按已验证的新 epoch 重建读状态；浏览器临时断线但目标 epoch 不变时恢复原阅读位置、已加载页和内存草稿。不同用户、不同目标、不同账号、不同 epoch 不复用旧缓存。
- 目标不可用、目录尚未物化、只读历史和已加载活动会话不能被混为一种连接状态。加载历史不能自动执行恢复。
- 可显示的原生 Thread ID 与复制到终端的命令保持原义，不显示内部复合键。

### 4.2 端口接口

按语义拆分，而非一个允许任意请求的通用 api client。界面与 Store 只依赖 Ports，不知道 URL、HTTP 版本或原生 RPC 方法。

```ts
interface SessionCatalogPort {
  listEnvironments(): Promise<EnvironmentSummary[]>
  loadCatalog(query: CatalogQuery): Promise<CatalogPage[]>
  scan(environment: EnvironmentScope): Promise<ScanResult>
  subscribe(listener: (event: WorkspaceEvent) => void): () => void
}
interface TranscriptPort {
  read(ref: SessionRef, query: TranscriptQuery): Promise<TranscriptPage>
  readActivity(ref: SessionRef, turnId: string, query: PageQuery): Promise<ActivityPage>
}
interface SessionCommandPort {
  send(ref: SessionRef, input: MessageInput, context: OperationContext): Promise<OperationResult>
  interrupt(ref: SessionRef, context: OperationContext): Promise<OperationResult>
  resume(ref: SessionRef, context: OperationContext): Promise<OperationResult>
}
interface InteractionPort {
  pending(ref: SessionRef): Promise<PendingSnapshot>
  respond(ref: SessionRef, request: InteractionRef, answer: UserAnswer): Promise<OperationResult>
}
```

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

### 5.3 启动和能力获取

保留 `/api/deployment` 的模式发现及重连行为，尤其网关故障不能默默回退至 Local。启动时初始化唯一 Adapter 实例，得到登录界面能力。登录后读取各自会话身份、运行环境和后端已有能力（v1 `capabilities`、v2 已知授权字段与相应目标接口）。对 v2 无法可靠获知的动态功能默认不显示，优先使用真实接口和已验证的能力契约。

初期实现不必增加新 HTTP endpoint。如果两种模式需要统一能力描述，后续采用向后兼容、最小必要、已认证的 capability schema 扩展，不能根据浏览器提交字段提升能力。登录前只提供必要的部署元数据。

## 6. 公共页面与交互设计

### 6.1 统一应用壳

- 同一套标题栏、侧边栏、用户头像菜单、主题、视口处理、错误/重连通知、移动端导航。
- Local：首页直接进入会话列表，唯一内部环境自动选择；Central：有已连接目标时默认允许进入会话列表，无目标时提供添加环境引导，环境管理仍可随时进入。
- Central 的运行环境页、用户管理页只在相应能力下出现。用户头像内统一资料、退出、按支持能力的密码/设备管理，不重复摆放按钮。
- 身份确认使用独立对话框，不遮挡正常聊天、不改变页面高度；账号权限变化关闭不再有权限的页面、清理对应状态。

### 6.2 会话目录、聊天和工具栏

- 一样的列表密度、行尾菜单、选中背景、红点/蓝点、标签、时间、分割线和批量模式；不为 Central 使用另一份列表模板。
- 平铺默认，目录归组按完整路径；Central 可筛选环境，同路径不同环境不合并。全局时间排序首先作用于分组，再在组内排序，会话无待交互不无故跳动。
- 同一 transcript/turn 呈现模型：默认最近最多 30 条文字，向上分页保持阅读位置，执行记录不默认加载，展开后有分页/收起，消息显示原生时间戳。
- 同一发送/停止组件，运行中仍叫“发送”，停止在左，发送在右，手机极窄时整组换行而不拆开。保持历史输入、粘贴/剪切、图片、队列、常用提示词和输入法。
- 模型/额度一行优先；窄屏按现有需求折叠或两行展示。用量按环境或账号标识节流刷新（现有 30 秒缓存基线），不因轮询闪烁、跳动聊天布局。
- 共用交互横幅区域，通知不抢占输入焦点；明确来源：会话名称及 Central 目标环境。原生批准/拒绝及问答选项、上下键/Enter 保留校验和人工操作，不自动发送审批。
- 同一批量管理面板，Central 的跨环境操作限制由能力和适配器显式显示/校验；不因统一 UI 自动扩大会话删除范围。

### 6.3 状态与数据迁移

- 共享无身份敏感性的外观偏好（主题、侧栏展开等），经过版本化迁移；账号、设备、目标偏好保留原作用域。
- 现有 Local 和 Central 偏好通过适配器读取原数据格式，必要时一次性迁移到统一前端形态，保留回退所需旧记录；不读取不必要的历史数据。不将用户实际工作目录、聊天内容、草稿、密码、SSH 私钥写入浏览器持久存储。
- 原有阅读位置、手动排序、置顶、已读、标签、目录折叠、通知静音不得被统一架构覆盖为默认值。不同模式之间不直接混合具有身份含义的偏好。
- 外观、输入及会话偏好的 schema 迁移独立于后端数据库迁移；本次不要求改变现有生产数据库结构、SSH 加密凭据或运行配置。

## 7. 分阶段实施计划

采用先建立边界、再逐步迁移、最后统一入口和删除旧代码的路线。避免一次性切换全部操作导致无法定位问题。所有阶段均以合成 App Server 和隔离浏览器夹具验收；真实永久删除仍只模拟。每阶段完成后更新实施记录、提交并推送，再开始下一阶段。

| 阶段 | 开发内容 | 进入下一阶段的验收条件 |
| --- | --- | --- |
| U0：基线冻结与功能审计 | 核对实际源码和 v1/v2 OpenAPI；完善功能×模式×角色清单；记录 Local/Central 当前桌面/手机界面截图、基准性能、目标作用域及关键交互；建立共用验收场景编号。 | 两套原工作台的现有测试通过；列出真实差异及未验收功能；建立基线版本和回退入口。 |
| U1：公共领域模型与能力接口 | 建立 domain 和 Ports、SessionRef、IdentityContext、FeatureAvailability；抽取基础错误类型、scope key 和纯函数；定义统一事件、状态生命周期，保留原 UI。 | 类型检查、纯函数/作用域测试通过；同 Thread ID 跨目标不会碰撞；能力矩阵和后端授权对应，未授权组件不挂载。 |
| U2：Local/Central 适配器 | 先实现身份、目标、目录、消息只读适配器与 WS 事件映射；接入真实 v1/v2 DTO 校验；随后明确操作端口的幂等、错误和结果策略。保留原接口和原工作台作为对照。 | 同一契约测试分别运行两个 Adapter；相同合成 DOM 语义结果，真实差异正常归一；无多目标混淆、无错误自动重放、无新增任意路径/端点。 |
| U3：统一目录、选择与偏好 | 抽取统一 Catalog Store、列表投影、会话行、分组、筛选、稳定排序、分页、批量选择与偏好适配。以多目标模型覆盖 Local 单目标。 | 桌面/手机目录对齐；跨目标同 ID/同目录、跨组选时、排序、分页、手动排序、标签 CAS、待交互红点均通过双模式验收。 |
| U4：统一聊天和输入 | 合并 Transcript Store、ChatView、消息回显、时间戳、执行记录懒加载、阅读定位、滚动锚点；迁移 Composer、发送/补充、停止、图片、提示词、队列和输入历史。 | 最近消息和分页正确；输入法、手机视口、双发去重、队列快照和未知操作测试通过；用户消息和 Native Echo 不重复；原生写操作范围正确。 |
| U5：统一状态栏、交互和生命周期 | 合并模型/权限/额度状态栏、Interaction Store 与横幅、结构化问答、原生审批、恢复/创建/重命名/归档/删除、批量和操作核对 UI。 | 人工审批、取消/过期、终端先答、并发重复、断线恢复、完整上下文/权限限制和模拟删除全通过；保留原有高级功能门控。无功能退化。 |
| U6：统一应用壳和差异功能 | 迁移根 AppShell、认证/账号入口、响应式导航、主题、重连；挂载现有环境及平台用户功能页；由统一能力注册表控制展示。双模式开发环境切换新根入口。 | Local 仅显示适用入口；Central 展示合法功能且 Web 身份确认、SSH 登记、密码记忆仍可用；登录、退出、切换身份、权限变化、新旧设备及网络异常均通过。 |
| U7：收口、清理与候选发布 | 删除已被公共模块替代的旧根页面、重复同步和代码；清理死 CSS/过期文档，复核 API 契约和选择方式；完整回归、真实授权只读验证、独立安装/构建。 | 只有一个会话工作台根入口，不存在两套页面业务实现；两个模式使用同一公共组件和 Store；全量测试、构建和回退验证通过后提交候选。 |

### 7.1 现有模块迁移去向

| 原模块 | 迁移去向 / 保留策略 | 阶段 |
| --- | --- | --- |
| `types.ts`、`centralScope.ts` 中的领域类型和作用域 | 拆分为 `domain/` 与对应 Adapter 的 Wire mapping；优先复用现有 Central 多目标设计 | U1–U2 |
| `api.ts`、两个 generated API 文件 | 保留 typed HTTP 基础设施和协议契约；模式特定请求、操作 ID 和 HTTP/WS 事件迁入各自 Adapter | U2 |
| `sessionCatalog.ts`、`centralCatalog.ts`、`sessionGroups.ts`、`SessionRow.vue` | 收口到公共 Catalog Store、统一会话行与分组；`sessionSorting.ts` 作为共同纯函数基线 | U3 |
| `preferencesSync.ts`、`centralPreferences.ts`、`preferences.ts` | 公共偏好模型、CAS 同步及作用域缓存；保留 v1/v2 各自数据读写格式 | U3 |
| `App.vue` 的聊天逻辑、`CentralSessions.vue` 的聊天逻辑、`CentralControls.vue` | 公共 ChatView、Transcript Store、Composer 和 Operation Store；`ChatItem.vue`、`ComposerInput.vue` 保留稳定公共接口 | U4 |
| `InteractionPanel.vue`、`CentralInteractions.vue`、`PendingCard.vue` | 公共 InteractionCenter 与独立 Pending Store；复用 `InteractionOptions.vue` 等已测试控件 | U5 |
| `StatusBar.vue`、`CentralStatusBar.vue`、`CentralSettings.vue`、额度详情 | 公共状态栏和目标作用域 Usage Store，按模型/用量接口能力渲染 | U5 |
| `LifecycleDialog.vue`、`CentralLifecycle.vue`、`CentralBatch.vue`、`threadLifecycle.ts` | 一套生命周期对话框、资格纯函数、批量与结果核对；本模式执行由 Adapter 负责 | U5 |
| `OperationsPanel.vue`、`CentralOperationHistory.vue`、两模式通知面板 | 公共面板 + 差异化支持能力，不伪造 v1 离线全量操作查询 | U5 |
| `App.vue`、`CentralApp.vue`、`ToolRail.vue`、`startApp.ts` | 统一根组件、认证与导航；完成旧入口回退验证后移除被替代的根及页面组合 | U6–U7 |
| `EnvironmentEnrollment.vue`、`EnvironmentConnection.vue`、`CentralIdentityDialog.vue` | 保留为能力驱动的专属工作流，接入统一 Environment/Auth Port；不在 Local 挂载 | U6 |
| `AccountMenu.vue`、`AccountProfile.vue`、`RememberLogin.vue`、`PasswordChangeForm.vue` | 公共账号基础控件；根据真实认证能力显示差异字段 | U6 |
| `style.css`、`theme.css`、`workspace-ui.css` | 保持现有主题与公共样式；按迁移顺序清理不可达规则，而非先重写全部 CSS | U7 |

阶段内的实际改名和物理路径移动以清晰、最少破坏为原则；只要语义边界和复用目标达成，不强制为了目录排列移动已经稳定的组件。

### 7.2 每阶段开发检查清单

- 先新增或调整对应回归测试，确认至少一项测试可覆盖本阶段实际差异。
- 优先迁移可独立验证的读取和公共纯逻辑；只有现有写操作安全约束能一一对应时才迁移执行入口。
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

### 8.2 浏览器场景矩阵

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

### 8.3 性能、维护质量与发布门槛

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

**建议执行顺序为 U0 → U1 → U2 → U3 → U4 → U5 → U6 → U7。** 这是一次架构整合，而不是仅统一颜色或者把 Local/Central 两个页面机械合并；最终只有一套会话工作台，用户看不到其不适用的功能。
