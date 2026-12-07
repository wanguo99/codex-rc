# Central-only 架构精简与重构开发计划

- 文档日期：2026-12-07
- 范围：最终只保留 Central（本机获授权运行环境、Linux / Windows 原生 SSH）。独立 Local 与 combined 彻底退役，不新增兼容层或迁移功能；旧版本保留在 Git 历史。仅现有 Central 授权与数据继续使用。
- 基线：整理前源码 `3de0629`；本轮直接退役旧模式与已废弃队列；Central 现有安全及数据语义不变。
- 状态：M0–M4 的直接退役与死代码清理已验证；M5 只读盘点已验证，M6–M7 继续进行。估算和目标不是已经完成的验收结果。

[文档索引](index.md) · [原共享前端重构方案](frontend-unification-plan.md) · [实施交接](enterprise-refactor-work-plan.md) · [发布验收清单](release-checklist.md)

## 1. 目标和范围

1. 消除未使用代码和重复实现，减少新增功能需要同时修改多个 UI 的情况。
2. 只保留 Central 认证、API v2、工作台和运行入口；本机作为明确授权的 Central 运行环境，与远程 SSH 环境统一管理。
3. 明确已经不再提供 UI 入口的能力（特别是队列）的直接退出范围；不将“按钮不见了”等同于“API 已无调用者”。
4. 将大型综合测试拆成可独立运行、稳定复用模拟协议的领域回归，保留旧版本回退验证。
5. 建立可核验、有保留策略、有容量预算的开发缓存和发布产物管理流程。
6. 不为重构而改变用户现有的行为、视觉设计、协议、安全策略或部署数据。

**非目标：** 不删除本机环境接入能力；不自动批准交互、不改 Codex 原生配置、不扩大 SSH 能力、不把 RC 改成通用终端；不清空真实数据、不直接删历史会话、不任意清理旧发布及备份；不创建稳定发行标签。

## 2. 盘点基线与问题分类

| 项目 | 清理前实测 | 判断 |
| --- | --- | --- |
| Git 跟踪内容 | 336 个文件、约 6.1 MiB | 源码整体体积不大 |
| 前端源码模块 | 133 个文件，132 个由入口静态可达 | 大部分不能按文件名认定废弃 |
| 后端 Python 模块 | 69 个，68 个由入口静态可达，余一为包初始化 | 没有证据表明整个业务模块可直接删除 |
| LocalWorkspace.vue | 3,890 行 | 独立工作台退出候选；迁移验收后整块移除，而不是合并 |
| SessionWorkspace.vue | 3,171 行 | 共用工作台仍承担大量编排和渲染 |
| interaction.mjs | 5,944 行 | 当前 Local 与旧归档工作台测试混合 |
| workspace-read.mjs | 3,470 行 | Central 多领域模拟回归集中 |
| 队列 | 当前 UI 已移除，v1/v2 API、适配器、操作记录仍存在 | v1 随旧模式退出；v2 队列兼容退出单独决策 |
| .local/ | 9.4 GiB 量级；47 套已识别历史构建含约 6.3 GiB 重复依赖 | 优先制定按类别清理策略，保留证据 |
| 已部署发布目录 | 12 套发布约 3.0 GiB；当前构建下 9 套静态检查点约 574 MiB | 必须保护当前、回滚及迁移依赖 |
| 静态资源 | 实际运行构建的静态目录约 73 MiB；当前工作树产物约 3.2 MiB | 旧指纹资源与备份需要区分 |

上述容量为盘点时的实测值，不代表其他运行环境。源码可达性是静态辅助证据，动态入口、Vue 模板引用、生成契约和测试夹具须进一步核对。实际部署以[当前交接](frontend-unification-progress.md#当前交接)为准。

### M0 本轮清理范围

| 事项 | 结论 |
| --- | --- |
| `dev/port-probe/index.html` | 早期网络连通性测试页面，无现有调用；移除，可从 Git 历史恢复 |
| `frontend/src/domain/capabilities.ts` | 仅有一个测试引用，从未在当前生产入口调用；移除该空置抽象及其独立测试，不删除实际权限/生命周期/身份/请求校验 |
| `frontend/src/domain/scope.ts` 的 `OperationRef` | 无任何引用的纯类型；移除，保留真实作用域及操作 ID 类型 |
| SessionWorkspace 的 `content` | 静态检查误报：实际由模板绑定 `ref="content"`，供 transcriptStore 的 ResizeObserver 使用；**保留** |
| 弹窗的 dialog、recoveryDialog | 模板绑定的真实引用，用于焦点恢复和导航；保留 |
| 队列接口、旧 Local/combined、旧测试 | 仍属于兼容路径；本轮不删除 |

M0 无后端 API、数据库 schema、授权及生产 UI 变化。对未被生产调用的 helper 不再保留独立测试计数；真实权限、过期请求、跨作用域、删除拒绝等测试必须继续执行。

M0 验收记录（2026-12-07）：

- 静态入口扫描清理后 132/132 个前端源码文件可达；被删除的抽象、类型和早期页面没有剩余源码引用。
- 12 项领域测试、Central 与旧 Local Chromium 模拟回归、前端类型检查/构建/格式及 Python Ruff 检查通过。
- 生产静态产物与上一线上前端 `642d927` 的干净存档构建逐文件一致（`diff -qr` 无差异），不需要重复发布。
- 53 个本轮文档内部链接检查、Git 差异检查通过。未修改线上服务、历史发布、构建缓存或独立参考项目。

## 3. Central-only 目标架构

本机接入与 Local 独立部署不是同一概念。只保留 Central 服务，不等于不能管理运行 RC 的 Linux 主机。

| 场景 | 最终接入 |
| --- | --- |
| 无 sudo 的单用户/单机 | 当前用户运行 Central，显式绑定自己的 Web 管理员与私有共享 Socket，无需额外 SSH |
| 单人多设备 | Central 登录后登记可信 Linux / Windows SSH 环境 |
| 多用户 | 独立 Web 账号，每人访问本人获授权目标，管理员角色不隐含目标权限 |
| 当前维护部署 | 已是 Central-only，保留现有 7002 HTTPS 地址与授权 |
| 旧 Local/combined | 直接退役，仅 Git 历史可追溯 |

```mermaid
flowchart TD
    Browser["Web 前端：RcApp / SessionWorkspace"] --> API["Central API v2 / WSS"]
    API --> Auth["Web 用户、设备、工作区及目标授权"]
    Auth --> Core["会话内核、原生协议、状态及操作记录"]
    Core --> Local["显式绑定本机私有 Socket"]
    Core --> SSH["可信 Linux SSH / 固定 Socket"]
    Core --> Windows["可信 Windows SSH / 固定官方代理"]
    API --> Data["Central 私有 SQLite / 凭据库"]
```

### 3.1 单一前后端与配置

- 前端只有 startApp → RcApp → SessionWorkspace 和 CentralAdapter，移除独立 Local 工作台、模式跳转及 Local 登录方式。运行环境类型和实际权限决定可用功能，不由部署模式决定。
- 保留领域端口、模板引用、作用域及数据完整性，不让展示组件拼接原生协议；Central 本机目标与远程目标共享同一 UI。
- 后端只挂载 Central v2 HTTP/WS，复用 sessions、rpc、transport、生命周期、通知、偏好和安全校验等内核，先核清共享依赖再删除 v1。
- 启动默认 Central，不需要再选择模式；默认回环 6202。旧 mode = "central" 和 --mode central 可继续接受作为兼容声明。旧 local / combined 配置明确报迁移提示，不允许静默打开或覆盖旧库。当前维护入口 7002 不变。
- 保留 central/local_target.py、Central 本机归属和绑定配置、已验证的同账号 SSH 机制。无 sudo 的用户也可以运行 Central；未获明确授权不自动提供任何环境。

### 3.2 旧模式退出与迁移

1. 核对旧 Local 独有功能，将仍有价值的功能迁入 Central 对应授权路径，不保留第二套工作台。
2. 旧安装使用原版本导出及回退；不得直接将旧 Local 库作为 Central 主库。没有旧数据的安装不需要迁移。
3. 复用 [本机环境迁移规范](central-local-target.md)，在隔离副本中核验系统账号、Web 所有者、原生 Codex 账户及 Socket 归属；按原 Thread ID 导入允许列表、标签、置顶、排序和已读，保留未知操作核对。无法证明归属不迁入，不写 Codex 原生历史。
4. 旧登录 Cookie、配对 token、登录设备及推送授权不得转换成 Central 登录；用户需要建立或使用 Central 身份并重新授权目标。不能因用户名相同自动信任。
5. v1/combined 退役按明确的兼容窗口公布。保持现有 Central v2 路径、标签页认证、目标协议及数据不变。必要的旧备份读取放在隔离迁移工具中，而非正常服务。
6. 真实迁移前先备份、核对、确认回退版本和兼容关系；失败使用原版恢复。当前 Central 数据不做无关迁移。

### 3.3 重点清理清单

| 候选 | 移除条件 |
| --- | --- |
| LocalWorkspace.vue、adapters/local.ts | Central 本机功能、旧客户端迁移和回退测试通过 |
| ModeSwitchLink.vue、旧模式 UI、Local token/配对登录 | 入口迁移提示通过；保留 Central 设备管理 |
| backend/codex_rc/web.py 的 v1 路由、独立 Local 配置及服务 | 共享内核抽离后移除运行路径 |
| combined.py、combined_backup.py、旧 unit/CLI | 离线迁移及旧归档回退验收；必要备份读取仅留离线工具 |
| v1 OpenAPI、生成类型、旧工作台专用测试 | 归档历史契约及测试；正常 CI 不再生成 v1 |
| 原生会话内核、Central 本机目标、授权、凭据及数据迁移 | 必须保留，不根据文件名批量删除 |

## 4. 分阶段开发计划

每阶段隔离验证、独立提交推送；真实切换前完成备份和回退核对。估算为开发人日，非交付承诺。

| 阶段 | 交付范围 | 前置 | 估算 | 状态 |
| --- | --- | --- | --- | --- |
| M0 | 无生产引用代码清理 | 盘点 | 0.5 | 已通过 |
| M1 | Central-only 依赖及本机功能基线（无新迁移层） | M0 | 1–2 | 已验证 |
| M2 | 统一入口、Central UI、移除 Local UI 分支 | M1 | 2–4 | 前端退役已验证 |
| M3 | 后端仅 v2、旧模式退出 | M1–M2 | 3–5 | 运行入口已验证 |
| M4 | Central 内部模块与队列精简 | M3 | 3–5 | 队列及废弃模块已验证 |
| M5 | 构建及发布产物治理 | M1，可独立 | 2–3 | 只读盘点已验证 |
| M6 | 测试、性能及数据一致性 | M2–M5 | 2–3 | 待开发 |
| M7 | 集成验收、升级回退、发布准备 | M6 | 2–4，另计长稳 | 待开发 |

### M1：基线及迁移边界

- 列出真实入口、import 图、动态加载、模板引用、CLI、systemd、生成契约及 Local-only 功能；区分共享内核、本机目标、独立旧模式。
- 无 sudo 的隔离夹具运行 Central 本机目标，覆盖目录、历史、模型额度、交互、偏好和设备；远程 Linux/Windows 能力保留。
- 不新增旧数据迁移或兼容层；保留现有 Central 数据保护与独立回退构建。未知归属、未知结果需显式处理，禁止接触真实迁移数据。
- 固定 v2 功能/API 基准，保留历史 v1/combined 测试及证据。

**验收：** 本机 Central 达到单机需求；隔离回退通过，输出可审查删除清单。

### M2：唯一前端

- RcApp 仅依赖 CentralAdapter、Web 登录与中心设备管理，清除本组件中不可达的 Local 分支。直接删除旧入口。
- 本机验收后，startApp 严格识别 Central 能力及协议，不加载 LocalWorkspace；旧入口明确显示退役与升级提示。保留 /central/、邀请、账号找回、独立标签页及会话定位行为。
- 移除 LocalWorkspace、LocalAdapter、只被旧入口使用的组件、样式和模式切换；保留模板 ref、焦点和滚动观察。拆分 SessionWorkspace 列表、聊天、输入、状态和交互。
- 统一显示及按目标授权的能力，不改变交互、排序和数据一致性。

**验收：** 生产依赖图无独立 Local 工作台及 v1 adapter；Central 本机/Linux/Windows、手机桌面、账号标签页和各功能模拟回归通过；旧归档回退仍可验证。

**已完成的先行精简（2026-12-07）：** 核对 startApp 调用后，RcApp 改为专用 Central 入口，移除不可达的 LocalAdapter、Local 设备面板、token/配对/SSH-only 登录分支和重复模式条件，独立旧 Local/combined 入口暂未退役。Central Chromium 工作台、标签页、工单回归及 12 项领域测试、类型构建、格式、干净存档构建比对通过；85 个文档链接核对通过。尚未发布到线上，本阶段仍需要完成 M1 基线及其余退役项。

### M3：后端、运维及旧数据迁移

- 抽出 v1 与 Central 共用内核，启动及 CLI 变为 Central 唯一模式；旧配置明确拒绝。
- 移除 v1 路由、旧 Local/combined 运行服务及专用配置；保留 Central 现有审计与备份数据保护。更新模板、CLI 默认值、服务管理和启动检查。
- 不新增 Local/combined 迁移工具；现有 Central 数据不改写。
- 生成 v2 OpenAPI/事件/TS 类型，将 v1 及 combined 历史契约归档。更新 CHANGELOG、升级与回退文档。

**验收：** 不挂载 v1 控制接口，不启动 Local/combined；Central 现有库兼容、旧配置明确错误，安全语义不弱化；隔离升级回退通过。

### M4：Central 内部精简

- 对单一 v2 目录、会话、交互、生命周期、偏好、模型及额度做一致性审计；消除多模式重复转换及未消费的端口。
- 队列 UI 已移除，从工作台必要端口移开；直接删除已废弃 v2 队列接口，保留历史操作显示，不自动取消原生队列。
- 拆分大型路由和仓库职责，保留对象授权、连接代次及事务边界；历史模式专属测试进入明确归档入口。

**验收：** 当前 v2 全量回归及生成契约一致；跨用户隔离、审批前核对、删除模拟、未知操作防重及历史操作均通过。

### M5：构建及发布保留

- 只读盘点、分类并预览可重建依赖、模拟副本、日志和验收证据、真实发布及私有数据。
- 保护运行版本、回退版本、数据迁移兼容点、历史旧模式回退构建。拟保留最近两套普通回退版本；规则需批准。
- 静态指纹按入口依赖、旧网页及 Service Worker 窗口管理。先隔离验证，后按明确授权回收；不删用户配置、凭据、真实会话。

**验收：** 干运行不改变文件；模拟保留边界及符号链接、容量可核查；真实清理另行确认。

### M6：测试及性能治理

- 拆分 Central 测试（登录/目标、目录、聊天、生命周期、交互、偏好、工单），复用合成夹具。旧 Local/combined 仅作隔离迁移与历史回退测试。
- 对比生产依赖、产物、测试时长、合成首屏及交互读取次数；保留现有 12 次无关版本变化不超过 2 次详情读取的基准。
- 清理模板引用误报、完善静态检查及 v2 契约 CI；不减少安全断言或关闭测试来换取性能。

**验收：** 三浏览器和现行全部 v2 功能、现有 Central 数据保护专测通过；量化性能不劣化。

### M7：综合验收及发布

- 干净存档构建、Central 单模式启动、可信本机与远程 Linux/Windows 隔离验证。
- 验证 Central 数据库及原版回退；核对单模式配置、监测、备份及 HTTPS。
- 执行发布清单规定的实际长稳时长、安全复核与获准真实设备只读联调；永久删除仅模拟，其他真实写入需专项授权。
- 更新 README、AGENTS、CHANGELOG、教程与配置；明确退役版本及升级路径。正式发布与许可证需所有者确定。

**验收：** 代码、UI、API、配置、运维及 CI 不再提供独立 Local/combined 运行方式，Central 本机接入保留；仅必要离线迁移工具及历史资料含旧模式信息。

## 5. 验证与阶段提交规范

每阶段按以下顺序执行：基线与作用域 → 实现 → 单元/模拟回归 → 类型检查与构建 → 差异与契约检查 → 干净构建复核 → 独立提交 → 按授权推送/发布 → 记录证据并进入下一阶段。

```bash
# 后端
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/ruff check backend tests scripts
.venv/bin/ruff format --check backend tests scripts

# 前端
npm --prefix frontend run test:domain
npm --prefix frontend run format:check
npm --prefix frontend run build
npm --prefix frontend run test:browser

# 契约变化时
PYTHONPATH=backend .venv/bin/python -B scripts/export-openapi.py
.venv/bin/python scripts/check-api-compat.py
npm --prefix frontend run api:generate
git diff --check
```

每次删除前核对 Git、实际依赖与兼容矩阵；前后端 API 变更需要独立提交、说明迁移契约，不在同一次纯 UI 重构中隐式引入破坏性变化。仅文档或无生产行为变化的代码清理不重启服务。静态发布应保留原可回退入口；后端更新仅在确认预期影响、备份、权限和服务回滚后执行。

## 6. 开发交接

- 本文是待开发工作清单，不替代已发布版本、原安全约束或[当前交接](enterprise-refactor-work-plan.md)。
- 后续按 Central-only 的 M1 基线及迁移边界推进；旧独立模式已经直接退出。M5 实际目录清理需明确授权及复核。
- 后续每阶段在[实施记录](frontend-unification-progress.md)或当前交接中记录 commit、测试结果、产物、部署状态和未完成项。失败阶段停在修复/复验，不将未验证项目标为完成。


### 2026-12-07 第一阶段：前端 Central-only

所有者明确不再开发 Local/combined 兼容层，直接退役，旧版本通过 Git 历史追溯。已删独立 LocalWorkspace、LocalAdapter、Local 组件、v1 前端访问路径、旧生成类型与独立 Local 浏览器套件（历史 Git 保留），保留 Central 本机目标。Central v2 工作台、标签页、主题、工单、退出、12 项领域、类型构建和格式检查均通过。后端退役为下一阶段；不改变实际服务和数据。

### 2026-12-07 第二阶段：服务入口及契约

默认启动仅 Central，TOML 可省略 mode，拒绝独立 Local/combined。移除旧 v1 服务、combined 及旧 SSH-only Web 服务、旧配置模板和 v1 契约生成。Central 本机目标、线程控制和既有数据安全保护未移除。旧模式测试从当前 CI 删除，保留 Central 安全、共享内核、真实隔离 SSH 模拟及版本回退测试；工单/邀请夹具改用 Central 独立账号，发布回退测试改为 Central。238 项后端测试、Ruff、v2 OpenAPI 生成及契约基线比对通过。实际线上配置和数据未改。

### 2026-12-07 第三阶段：队列和废弃模块

提交 `c72f380`：删除 v2 队列路由、领域类型、适配器及存储实现；模拟验证返回 404，原生队列不受影响。移除独立旧认证、账户、推送、生命周期实现及无用偏好存储。保留既有 Central 历史记录保护和未知操作审核。221 项后端测试、12 项前端领域测试、Central Chromium 回归、类型构建、格式、Ruff 和 v2 契约比对通过（排除已退役队列路径）。

### 2026-12-07 第四阶段：构建产物治理

使用 `python3 scripts/inspect-build-artifacts.py --root .local` 只读盘点历史构建依赖，输出 JSON。不跟随符号链接、不跨文件系统，不检查或删除实际发布、配置和数据。两个隔离测试验证保留边界、容量与只读性质。本机实测 45 套候选、约 5.88 GiB 逻辑文件字节，其他 1203 个顶层条目不进入候选；该数字不是可保证释放的磁盘空间。候选需人工核对运行与回退依赖后才可清理，本次未删除。
