# 前端工作台架构与代码入口

[统一功能清单](../product-inventory/README.md) · [交互矩阵](frontend-matrix.md) · [分支进度](frontend.md) · [前端测试](../testing.md#前端)

FE13.1 已将新版工作台移至 `rust-frontend/`，源码导航已随之调整。原版 `frontend/` 继续跟随主线。下文的 FE11 指标及历史记录仍以各自的提交为准。

FE11 对应清单 `da458a80`、产品 `d2da14d9`。FE0 至 FE10 的[历史记录](frontend-fe10.md)对应清单 `96bfb982`、产品 `ee625a36`。[视觉与性能基线](frontend-performance.md)取自前端分支起点 `bfc1b09c`。本文说明当前源码的职责分配。按 W 号复核时，保留原条件、异常分支和设备要求，另查[本轮版本和验证边界](frontend-fe11.md)。

## 从启动到会话

1. [main.ts](../../rust-frontend/src/main.ts) 加载 [startApp.ts](../../rust-frontend/src/startApp.ts)。启动层检查部署能力，设置输入限制，再加载应用外壳。
2. [RcApp.vue](../../rust-frontend/src/app/RcApp.vue) 使用 [useWebSession](../../rust-frontend/src/auth/useWebSession.ts) 管理 Web 身份，创建工作台适配器。认证后按需加载[工作台入口](../../rust-frontend/src/app/SessionWorkspace.ts)，以身份键挂载工作台，单独注入终端端口。
3. [SessionWorkspace.vue](../../rust-frontend/src/workspace/SessionWorkspace.vue) 组合各功能和状态，向 [WorkspaceFrame.vue](../../rust-frontend/src/workspace/WorkspaceFrame.vue) 提供列表、聊天与面板。桌面和窄屏共用会话选择与正文读取。手机主动返回列表后，刷新留在列表。

## 状态与失效边界

| 场景 | 从哪里查 | 职责 |
| --- | --- | --- |
| 目录刷新 | [运行调度](../../rust-frontend/src/application/runtime/useWorkspaceRuntime.ts)、[刷新流程](../../rust-frontend/src/application/queries/workspaceRefresh.ts)、[目录协调](../../rust-frontend/src/features/catalog/useCatalogCoordinator.ts) | 核对授权环境，按目标读取目录，处理部分失败，按仍有效的作用域裁剪状态。 |
| 行操作 | [会话行菜单](../../rust-frontend/src/features/catalog/useSessionQuickActions.ts) | 只允许一个行菜单展开。会话筛选、目标筛选或移动布局改变时收起。旧行的关闭事件不能关闭新行。根据偏好忙碌状态和管理权限给出可用操作，执行时由生命周期模块重新检查当前行。 |
| 选择与恢复 | [会话选择](../../rust-frontend/src/workspace/useSessionSelection.ts)、[页面历史](../../rust-frontend/src/shared/browser/openSessionHistory.ts) | 按设备、用户和工作区核对定位信息。用目标、连接代次和原生会话 ID 区分会话，恢复时复核账号范围及目标配置版本。 |
| 实时与正文 | [工作台订阅](../../rust-frontend/src/application/realtime/useWorkspaceRealtime.ts)、[事件适配](../../rust-frontend/src/adapters/events.ts)、[正文读取器](../../rust-frontend/src/workspace/transcriptStore.ts) | 工作台事件连接按当前身份建立，正文订阅只指向一个明确选择。历史分页与实时增量分别处理。独立终端使用自己的连接。 |
| 偏好与弹窗 | [偏好及额度](../../rust-frontend/src/application/queries/workspaceAccess.ts)、[会话查询](../../rust-frontend/src/workspace/runtime/sessionQueries.ts) | 多目标排序提交前和返回后逐一核对目标。模型、输入历史、删除诊断和终端入口读取受各自的选择及取消信号约束。[弹窗焦点](../../rust-frontend/src/shared/accessibility/dialogFocus.ts)仅在没有其他控件接管时回到可见、可用且仍在键盘顺序中的入口。 |
| 消息与待处理 | [命令与回执](../../rust-frontend/src/application/commands/)、[待处理请求](../../rust-frontend/src/application/interactions/) | 消息投递、操作核对与请求处理分别维护。进入聊天不清除待处理状态，断线不自动重放写入。复核失败后，[行提示](../../rust-frontend/src/features/interactions/useSessionInteractions.ts)保留同目标、同代次且修订未落后的已核验请求。[待办索引](../../rust-frontend/src/application/interactions/pendingIndex.ts)在重新取得完整结果前继续阻止响应。 |
| 输入与附件 | [工作台](../../rust-frontend/src/workspace/SessionWorkspace.vue)、[草稿](../../rust-frontend/src/features/composer/draftsStore.ts)、[失效处理](../../rust-frontend/src/workspace/runtime/workspaceInvalidation.ts) | 目录和控制返回的配置版本不同时暂停编辑、撤销控制并复核。即使会话键相同，变更账号或配置也会使旧剪贴板和附件读取失效。区分暂不可见的草稿和空稿。 |
| 退出与失权 | [运行资源](../../rust-frontend/src/workspace/runtime/workspaceLifetime.ts)、[失效处理](../../rust-frontend/src/workspace/runtime/workspaceInvalidation.ts) | 停止调度时释放待办读取、分页、正文与实时订阅。区分身份过期、目标失权、单会话拒绝和本地清理，按对应范围撤下私有状态。 |

## FE13.12 面板与定位

下表对应 `1c34001d`。每次加载只服务于发起它的打开操作，关闭、更换对象或卸载后，旧返回既不能打开面板也不能关闭后继面板。

| 模块 | 输入、持有状态与清理 |
| --- | --- |
| [workspacePanels.ts](../../rust-frontend/src/workspace/workspacePanels.ts) | 设置、操作记录、批量、创建、生命周期、菜单、任务各有独立模块引用。业务模块继续管理打开意图、权限及写入。待加载遮罩和取消使用同一项选择，批量沿用列表内状态，浮动计划保留输入。菜单失败只在工作台仍挂载且无新菜单时尝试恢复丢失的焦点。 |
| [dialogLoader.ts](../../rust-frontend/src/shared/ui/dialogLoader.ts) | 同步监听初始及后续意图，下一微任务才发起导入。Vue 清理回调使旧加载失效。仍有效时才发布默认组件和同批具名子组件。浏览器动态导入本身可以继续，不重放操作。 |
| [sessionDialogs.ts](../../rust-frontend/src/workspace/sessionDialogs.ts) | 详情同步打开，模型、额度与历史按需导入。选择、归档及作用域销毁都作废未决序号并清空来源。发布前复核当前对象、连接性、背景隔离和焦点。关闭查找时尊重已经移入其他控件的焦点。 |
| [通知查询](../../rust-frontend/src/application/runtime/useNoticeNavigation.ts)与[工作台消费](../../rust-frontend/src/application/runtime/useWorkspaceNotifications.ts) | 页面、设备、票据三个信号贯穿目录返回。用户选行、行内操作、明确返回或从连接查看设备会取消旧票据。自动恢复不会抢先作废有效通知。消费前核对目标、原始会话号、活动状态和授权代次。 |
| [useCatalogScan.ts](../../rust-frontend/src/features/catalog/useCatalogScan.ts) | 本轮记录发起时的设备集合，所有请求结束后重查每个连接代次。失效显示未确认，继续刷新。筛选变化不替换已派发集合，作用域退出清理提示定时器。 |

以 `80297ec4` 为前值，工作台由 2,608 行变为 2,573 行。按同一 Vue 编译器的 `compileScript().bindings` 计，包含导入的绑定从 568 降到 562，TypeScript 语法树内显式 `watch` 调用仍为 8。该口径与旧的顶层绑定统计不同。工作台仍集中装配目录、编辑器、阅读和命令，是后续维护风险。当前改动重点隔离异步生命周期，未引入新的全局状态。类型与运行时依赖检查覆盖 416 个源码文件，`node scripts/check-architecture.mjs --inventory` 输出空对象。组件失效与实际分包检查见[阶段复验](frontend-fe13-coverage.md#fe1312-工作台职责与失效处理)。

## 接口与依赖

[按需面板](../../rust-frontend/src/shared/ui/dialogLoader.ts)将组件代码缓存和打开意图分开。工作台同时启动管理菜单和直达任务的加载，预览本身不读取任务数据。已加载菜单中的任务入口也必须经过同一个加载器。用户取消、切换选择或失去原入口后，不允许过期结果启动详情请求。设置、操作记录、教程和菜单编辑同样保留等待时的关闭途径。加载错误、失焦和主动再次打开分别验证，见 [R26](frontend-fe11-repairs.md#fe117-第二轮回归后补修)。

第三轮冻结前，工作台单文件仍有 2,611 行，顶层 409 个绑定、31 个函数、9 个 watch，直接运行依赖 56 个。它承担多类视图的装配，也还负责协调失效顺序。Vue 和 TypeScript 共 412 个本地脚本文件，运行依赖 763 条，计入类型共 1,322 条，均无循环。静态图不能反映回调的先后约束，后续应优先按状态所有者维护，避免仅移动代码。

工作计划的[数据适配](../../rust-frontend/src/adapters/v2/tasks.ts)保留上报编号和失败说明，[详情读取](../../rust-frontend/src/application/queries/taskDetails.ts)负责作用域、取消和临时故障，[本轮请求](../../rust-frontend/src/application/commands/usePlanRequest.ts)区分消息回执、方案回复与清单上报。[阶段规则](../../rust-frontend/src/domain/planStages.ts)核对轮次、内容和进度。[浮窗](../../rust-frontend/src/features/tasks/PlanWindow.vue)管理拖动和键盘调整，[尺寸存储](../../rust-frontend/src/shared/browser/planSize.ts)只记宽高。[视图加载](../../rust-frontend/src/features/tasks/useTaskView.ts)与详情读取并行，计划工具、目标与子智能体按当前区域分别加载。

[审批卡片](../../rust-frontend/src/features/interactions/InteractionPanel.vue)只接收可用的快捷同意按钮，交给[焦点工具](../../rust-frontend/src/features/interactions/interactionFocus.ts)核验可见性、编辑和遮挡状态。[卡片切换](../../rust-frontend/src/features/interactions/useDockFocus.ts)传递来源，[目录列表](../../rust-frontend/src/features/catalog/sessionListStore.ts)在待处理行提到前面后核对原按钮是否仍存在。焦点操作不提交答案。

[工作台端口](../../rust-frontend/src/ports/workspace.ts)组合目录、生命周期、正文等能力。[ApiV2Adapter](../../rust-frontend/src/adapters/v2/workspace.ts)绑定实现。功能模块按需接收端口，页面通过适配层访问同一套 v2 契约。Python 与 Rust 的能力、前置条件和拒绝结果仍须分别验证。

下表当前入口相对 `rust-frontend/src/`。旧路径仅用于查找迁移前的引用。

| 旧入口 | 当前入口 |
| --- | --- |
| `api.ts` | HTTP 传输在 `adapters/http/client.ts`，v2 请求和路径辅助函数在 `adapters/v2/requests.ts`，错误分类见 `shared/requestFailure.ts`。 |
| `adapters/apiV2.ts` | 装配在 `adapters/v2/workspace.ts`。目录、生命周期、正文、任务、命令及操作回执分别在同目录对应模块。 |
| `adapters/ports.ts`、`features/catalog/catalogSource.ts` | 工作台组合接口在 `ports/workspace.ts`，目录、生命周期和正文接口在 `ports/catalog.ts`、`ports/lifecycle.ts`、`ports/transcript.ts`。 |
| `types.ts` | 会话领域类型在 `domain/session.ts`，响应转换在 `adapters/v2/sessions.ts` 和 `adapters/v2/interactions.ts`。通过 `adapters/v2/schema.ts` 引用生成的 v2 类型。 |
| `workspace/readFailure.ts` | 读取错误提示与重试分类在 `shared/readFailure.ts`。 |

[架构检查](../../rust-frontend/scripts/check-architecture.mjs)先查运行时依赖环，再加入类型边，检查纯类型环和混合环。继续限制退役入口、跨层依赖、网络调用和生成类型引用。[例外清单](../../rust-frontend/tests/fixtures/architecture-budget.json)为空。[反例测试](../../rust-frontend/tests/architecture.mjs)含 Vue 单文件组件、类型再导出和内联类型引用。检查器只能看到可静态解析的依赖，工作台传入的回调和初始化时序仍需运行验证。

历史测试的路径适配由[隔离回放工具](../../scripts/frontend_acceptance/fixtures.py)在临时副本中执行。[历史证据检查](../../scripts/frontend_acceptance/ledger_sources.py)分别定位原产品提交、测试提交与实际归档。当前源码的[路径映射](../../scripts/frontend_acceptance/fe11_locations.py)只作定位。静态检查、合成浏览器、同包服务配对和真机的证据分别记录。

## 2026-12-30 · FE13.14f 目录与待办的生效范围

- [工作台失效处理](../../rust-frontend/src/workspace/runtime/workspaceInvalidation.ts)区分行拒绝和目标拒绝。撤销单行会使已经开始的目录成功结果失效，同时保留该目标并行读取返回的有效拒绝。目标本身被拒绝或连接换代才释放整个目标范围。
- [目录协调器](../../rust-frontend/src/features/catalog/useCatalogCoordinator.ts)在普通视图首次读取为空时，允许有待办的目标重新取一次活跃快照。首次索引也空时，[等待逻辑](../../rust-frontend/src/features/catalog/catalogRefresh.ts)复用已经发起的历史页，监听同一目标和代次的完整索引。历史页完成、拒绝或选择失效都会释放等待。展示的数据和原生活跃性仍由目录端点与现有授权决定。
- [正式待办索引](../../rust-frontend/src/application/interactions/pendingIndex.ts)按目标、代次、读顺序和授权更新状态。[新键发现](../../rust-frontend/src/application/interactions/discovery.ts)每目标最多暂存一份完整且不早于派发修订的迟到结果。[详情读取](../../rust-frontend/src/application/interactions/details.ts)可核对这些键并投影只读预览。正式索引、红点、操作锁、答题权限和草稿裁剪各有原核验条件。
- [共享读取](../../rust-frontend/src/application/interactions/snapshotReads.ts)区分各自等待和共同请求。离开一个位置只取消自己的等待。最后一个等待者退出、作用域被撤销或连接失效时，结束对应共享请求，后续新读独立。保留底层超时和返回后的作用域检查。
- [偏好状态](../../rust-frontend/src/features/catalog/preferencesStore.ts)按派发时已知的目标修订去重。偏好账户的写入修订与目标刷新标记仍分别核对。

上述边界的原始反例、负例与浏览器回归见[专项记录](frontend-fe13-acceptance.md#fe13-races)。Rust 端实际时序仍待独立联调。

<a id="fe13-frozen-architecture"></a>

## 2026-12-30 · FE13.15c · 固定候选的依赖和清理顺序

以 `0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b` 的 `rust-frontend` 为准。**面板生命周期已能独立验证，工作台仍集中协调跨模块状态。** 业务入口已有 19 个功能目录，均有公开的 `index.ts`。6 条跨功能的本地运行依赖均走公开入口。适配器之外直接引入底层请求的模块为零。架构检查器单测 11/11，身份静态预算为 16 处共 18 个调用或引用，[工作台面板](../../rust-frontend/tests/fe13/workspace-panels.test.mjs)和[弹窗](../../rust-frontend/tests/fe13/workspace-dialogs.test.mjs)合计 30/30。

### 依赖复核

[架构检查器](../../rust-frontend/scripts/check-architecture.mjs)处理 314 个 TypeScript 和 104 个 Vue 文件，包含按约定视作空节点的生成类型。按文件路径对去重。运行时以及计入类型的全图均未发现循环。静态图不含外部包、样式、公共文件或 Worker 的 URL 启动关系。另查[流程图入口](../../rust-frontend/src/flowchart.ts#L96)与[对应 Worker](../../rust-frontend/src/flowchartWorker.ts)，未见本地回边。

| 依赖范围 | 全图边数 | 工作台直接依赖 | 从工作台可达的其他模块 |
| --- | ---: | ---: | ---: |
| 静态运行 | 754 | 51 | 206 |
| 加入按需加载 | 792 | 51 | 289 |
| 再加入类型 | 1354 | 58 | 314 |

可达的模块计数不能推算初次下载量或运行请求数。实际分包与加载见[性能报告](frontend-fe13-performance.md#fe13-perf-frozen)。

| 工作台同口径 | `80297ec4` | `1c34001d` | `0c923c75` |
| --- | ---: | ---: | ---: |
| 全文件行数 | 2608 | 2573 | 2609 |
| Vue 编译绑定，含导入 | 568 | 562 | 567 |
| 其中导入绑定 | 104 | 97 | 97 |
| 显式 watch / computed 调用 | 8 / 28 | 8 / 28 | 8 / 31 |
| 模板事件 / 属性绑定指令 | 121 / 305 | 121 / 305 | 121 / 308 |

### 哪里仍然需要谨慎

1. [工作台](../../rust-frontend/src/workspace/SessionWorkspace.vue)脚本 1526 行、模板 951 行。其次为[正文状态](../../rust-frontend/src/workspace/transcriptStore.ts) 866 行、[终端](../../rust-frontend/src/features/terminal/TerminalPane.vue) 785 行。面板抽取已把七处按需加载、关闭和失焦交给[协调模块](../../rust-frontend/src/workspace/workspacePanels.ts)和[通用加载器](../../rust-frontend/src/shared/ui/dialogLoader.ts)。模型、额度、历史和详情的选择与关闭由[会话弹窗](../../rust-frontend/src/workspace/sessionDialogs.ts)管理。各业务模块持有权限与触发意图，工作台将这些状态传给对应的协调器。
2. [失效处理](../../rust-frontend/src/workspace/SessionWorkspace.vue#L261)延迟解析清理回调。第 929、1296、1416 行分别为会话管理、交互、目录协调传入有 27、22、24 个语法成员的配置对象。模块间无循环仍可能在通知回调中重复刷新。后续改变选择或权限时，需核对目标和代次失效、请求取消、交互撤下、草稿去留、终端和阅读清理的先后。
3. [工作台适配器](../../rust-frontend/src/ports/workspace.ts#L19)组合 12 个接口和 5 个子端口。工作台脚本仍有 19 处 `props.adapter`。新增业务入口宜按消费方明确需要的读写范围。[操作记录](../../rust-frontend/src/application/commands/operationJournal.ts#L70)仍直接使用 `sessionStorage`，保留访问失败时的内存回退。跨设备恢复、身份隔离和持久化变更需一起检验。
4. [运行时停止](../../rust-frontend/src/application/runtime/useWorkspaceRuntime.ts#L94)先中止生命期和当前作用域，再清理定时器并调用释放入口。[工作台释放](../../rust-frontend/src/workspace/runtime/workspaceLifetime.ts#L56)有重复保护，取消待处理读取和分页，清理额度、正文、实时连接和提示计时器。实际切换的独立订阅与堆采样见性能报告。短时夹具仍不能证明长期无泄漏。

### 复算

固定检出并按锁安装依赖后，在仓库根用 Bash 运行。Node 22.23.5、Vue 3.5.45、TypeScript 5.9.3。先直接运行未修改的检查，再经管道在内存中记录每次已解析的本地导入，输出文件数与 Vue 绑定数，以及上表三个层次和各自的计数。第二次检查要求违规明细为空。源文件、规则、预算和仓库内容都不改写。历史组件用相同编译器分别对各提交的脚本和模板计数。

~~~bash
set -euo pipefail
cd rust-frontend
npm run quality:architecture
npm run test:auth-inventory
node --test --test-concurrency=1 tests/fe13/workspace-{dialogs,panels}.test.mjs
cd scripts
{
  sed '/if (runtime) graph.get(file).add(target)/i\      edges.push([file, target, !runtime ? 2 : ts.isCallExpression(node) ? 1 : 0])' check-architecture.mjs
  cat <<'NODE'
import { compileScript } from 'vue/compiler-sfc'
const files = await collect()
const edges = []
assert.deepEqual(inspect(files, { checkTypeCycles: true }), {})
const name = 'workspace/SessionWorkspace.vue'
const { descriptor } = parse(files.get(name), { filename: name })
const compiled = compileScript(descriptor, { id: 'metrics' })
console.log(files.size, Object.keys(compiled.bindings).length)
assert.ok(edges.length)
for (const level of [0, 1, 2]) {
  const graph = new Map([...files.keys()].map(file => [file, new Set()]))
  for (const [from, to, kind] of edges) if (kind <= level) graph.get(from).add(to)
  const seen = new Set([name])
  for (const here of seen) for (const to of graph.get(here)) seen.add(to)
  const count = [...graph.values()].reduce((n, list) => n + list.size, 0)
  console.log(level, count, graph.get(name).size, seen.size - 1)
}
NODE
} | node --input-type=module
~~~

## FE13.16 · 交付源码范围

`0c923c75..5cc8be9c` 的产品目录只修改了 [SessionWorkspace.vue](../../rust-frontend/src/workspace/SessionWorkspace.vue#L1667) 正在加载时的段落样式类和 [theme.css](../../rust-frontend/src/shared/styles/theme.css) 对应占位。无新增 import、控制器或状态，所以上节依赖图仍适用。工作台现为 2,615 行，脚本区未变。B 包的架构门禁实际扫描 418 个源文件，适配层外直接引入请求的文件为 0。身份预算为 16 个位置、18 个调用或引用。

前端模块的职责和清理顺序可据上文复查。工作台直接静态依赖仍达 51 个。后续如果再改批量工作流，应连同选行、范围核验、面板加载和终止条件一起审查。优先保留已经能独立验证的功能边界，避免为压低单个文件行数再加一层只传递全部状态的包装。目录上传的最后校验依赖服务接口，见[上传交接](frontend-fe13-pairs.md#fe13-stopped-pairs)。
