# FE11 前端复审、同步与验收

[分支进度](frontend.md) · [重构目标与分工](frontend-matrix.md) · [FE10 历史证据](frontend-fe10.md) · [产品清单维护约定](../product-inventory/MAINTENANCE.md)

## FE11.1 合并前版本

2026-12-28 在 `feature/rust-rc-frontend` 上核对本地和远端。开始时工作树干净。以下对象固定本次复审范围，后续文档提交不改变被审版本。

| 对象 | Git 标识 |
| --- | --- |
| FE0 起点 | `bfc1b09c4f9393f3b209b6101c4226cdcf0cc48b` |
| FE10 末次前端源码 | `60692e611c030009ecd6600fe96a9139711f77b0` |
| 收尾交接与复审基线 | `68b918a5dd50b7dfe09cfb6b86717233c935f515` |
| 基线整树 | `1cc42c476bba442bdfd11265d80c9b21e6048bf7` |
| 前端目录 / 前端源码 | `3f24333f10bda69b3f460e0aa906546fff008107` / `76a5c9f6c2f924040681fad0bef30c1b336e8337` |
| Python 后端 | `87777da5dfb68508e64dd7a260f518033e39a445` |
| 原产品 / 清单提交 | `ee625a36f66970bac240df47b4d9909e194d5e2a` / `96bfb9827022a14cb3f346e90b5b1b418ddf2cd9` |
| 原清单目录 | `e219a5e2609b75097794d6c25c35ab8b09852e76` |

起点之后共 135 个第一父链提交。`60692e61..68b918a5` 的前后端目录无差异，验收脚本及证据另按提交核对。Linux x86_64，Python 3.13.5、Node 22.23.5、npm 10.9.9。接手时本地依赖中的 Terser 5.44.1、Vite 7.3.7 与锁文件的 5.51.4、7.3.8 不一致，分别识别历史环境与干净安装结果。

### 从仓库根目录复核

```bash
git rev-parse 68b918a5^{tree} 68b918a5:frontend 68b918a5:frontend/src 68b918a5:backend 68b918a5:docs/product-inventory
git rev-list --first-parent --count bfc1b09c..68b918a5
git diff --exit-code 60692e61 68b918a5 -- frontend backend
git diff --exit-code 96bfb982 68b918a5 -- docs/product-inventory backend docs/api-v2.json docs/events-v2.json
lab=$(mktemp -d)
git archive 68b918a5 | tar -x -C "$lab"
npm --prefix "$lab/frontend" ci
npm --prefix "$lab/frontend" run build
npm --prefix "$lab/frontend" run quality:budget -- --full
```

依赖、浏览器、构建产物、运行状态和测试原始日志留在各自私有目录。需要按提交查 Git 对象的归档脚本在有完整历史的前端副本运行。只从 Git 对象导出主线和 Rust 的输入，保持其他工作树、用户业务、共享后台及服务部署不变。

## 各阶段交付与验收条件

| 阶段 | 范围与交付物 | 验收条件 |
| --- | --- | --- |
| FE11.1 | 版本、依赖与计划 | 本地与远端前端一致，代码树、证据版本及复现入口可追查 |
| FE11.2 | 独立复审报告 | 合入前核对 FE0–FE10 各阶段、全量 F/W、后继与证据。列问题、重现条件、位置、影响和建议 |
| FE11.3 | 主线增量与合并预演 | 逐提交区分行为、契约、清单和文档，列出冲突及双方保留内容 |
| FE11.4 | 合并与产品适配 | 主线为合并父提交，清单、Python、契约与主线一致，验证新旧入口及异常分支 |
| FE11.5 | P0/P1 修复 | 关键场景可复现，修复前后对照，确认受影响和相邻作用域的行为 |
| FE11.6 | P2/P3 与证据工具 | 检查分层、可维护性、体验、历史证据反查和新增编号，保留原有测试门槛 |
| FE11.7 | 候选构建与浏览器验收 | 类型、规范、单测、构建和预算，三内核桌面及模拟触控，失败及跳过逐项记录 |
| FE11.8 | A/B/C/D 联验 | 主线与重构前端各配同一 Python、同一 Rust，核对实际嵌入资源、双设备事件、回读、拒绝和未知结果 |
| FE11.8a | 联验中发现的回归 | 原例复现并分别修复手机末端遮挡和审批收起抢焦，验证最终候选打包、三核与双后端 |
| FE11.9 | 负载与资源 | 记录大目录、长文本、首屏、响应、回收与故障恢复。按 2026-12-29 用户指示取消长稳，已启动的长测提前结束，不计通过 |
| FE11.10 | 最新进度与合并判断 | 双向复核编号、版本、实现与证据，分列修复、剩余差距、后端依赖、环境限制，复查推送 |

阶段按表中顺序收口。固定构建完成后可提前启动耗时的隔离验证。通过、部分验证、差距、静态检查、环境受限及测试异常按每次实际证据注明。合成目标、浏览器模拟、服务派发和真实设备的结论分开。业务成功需要相应的结果断言，失败保护需核实未误发或重放。缺少证据时保留未验条件。

## FE11.2 独立复审

[合并前报告](frontend-fe11-review.md)逐项核对历史分工、全部 F/W、证据版本和反例，并登记 10 组问题。各阶段的判断使用各自实测版本，原始记录保持不变。

## FE11.3 主线增量和合并预演

2026-12-28，复审提交 `e3ed4906655318c9a12b30d0051409ba6ddfd3cc` 已推送，再读取远端。共同祖先 `96bfb982`，主线 `da458a803aaf7f6df15401a7d52d39b51d5a1ed5`，最后产品 `d2da14d917715d34221e4a256170fbf2d854653e`。Rust `ff32750251c4a90a10a869c5be257b3e7c32664f` 的 rust 目录与 `d3feafed` 相同，树为 `48ce7e377f09f0370d5e62331d467eaea78cd55d`。仅在私有副本使用这些对象。

| 主线输入 | 标识 |
| --- | --- |
| frontend | `b5383c1bc79ffa13291e8f955014bd1b7789b46a` |
| backend | `3e5a63ac68752447f6e3ae6d9ae9ac78c84b9b28` |
| docs/api-v2.json | `99948230970fedf6b9cf6fed3ff30d25267ce07b` |
| docs/product-inventory | `1ec15fd4b2e559f071b45573183e110c44f7bf77` |
| 锁文件安装的主线 HTML SHA-256 | `5717cb981f5975a4ed575df3632bdba715f69255a1037841ecbcba8c782b6aa5` |

13 个提交，共 94 个文件，增加 1,955 行，删除 797 行。6 个产品提交逐一比对 [提交清单](../product-inventory/changes/main-commits.jsonl)的文件集及[定义变化](../product-inventory/changes/definitions.jsonl)。另有 6 个随批清单与交接提交和最终的 `da458a80` 清单补齐。下列 74 次定义变更去重为 14 F、50 W，与 24 域原始 JSONL 的真实变化一致。没有增删编号、改变后继或修改生效映射。六批[主线验收](../product-inventory/changes/verification.jsonl)均注为部分验证。表中省略的前缀延用本格最近一个完整编号。

| 产品 / 同批交接 | F | W | 需要保留的结果 |
| --- | --- | --- | --- |
| `c6741182` / `e7bba60f` | F18-011、014、109 | W19-027、028、035、038、109、112 | 标题移动、触控与键盘调整、窗口约束、阶段独立折叠 |
| `3154bc26` / `4824a6a8` | F18-011、014、112 | W19-027、028、035、109、772、773、347、774 | 只记尺寸，复位清除。当前阶段单行，讨论模式用方案，普通模式用计划 |
| `40cd74db` / `3e025250` | F18-012、013、014、016 | W19-108、115、117、114 | 只用有效非空清单替换。重启、重连或换轮仍可见上次记录，旧清单不能确认本轮 |
| `3e83892a` / `15c6bda0` | F09-079、080 | W08-130 至 134、W09-156、157、W08-071 至 074 | 打开的普通和置顶行保留底色和色条，区分批选、悬停、焦点及强制色彩 |
| `f55694f5` / `e3ecafe6` | F15-015 | W18-276 至 279、555 至 557、561 至 567 | 可用前台审批聚焦同意本次，输入、组字和人为改选不受打扰，卡片切换和关闭传递焦点 |
| `d2da14d9` / `6e5a0708` | F18-012、015、060、061、113、109 | W19-105 至 108、349 至 351、356、358、777、778、517 | 阶段与方案各自确认，重复上报也可确认，重新生成需确认，60 秒重读不重发，保留失败原因 |

### 七处冲突与非冲突移植

在只读共享对象的私有克隆中执行 `git merge --no-ff --no-commit da458a80`，核对三方内容和所有自动合并路径。以下是前端分支的处理约定。

| 冲突路径，相对 frontend | 来源和处置 |
| --- | --- |
| `scripts/check-build-budget.mjs` | 主线增加任务、计划和聚焦额度。重构已有依赖图、控制器与全量检查。保留分支原门槛，核对新增代码实际大小和分包去向 |
| `src/InteractionDock.vue` | 撤销旧路径。将前台切换、焦点继承、回退接入 `features/interactions/useDockFocus.ts` 和面板端口，沿用分支的渲染后协调 |
| `src/adapters/apiV2.ts` | 撤销旧聚合器。在 `adapters/v2/tasks.ts` 从 thread 取 planReportId，从详情取 planIssue，保留当前的作用域核验 |
| `src/features/interactions/InteractionPanel.vue` | 保留分离的 QuickApproval、风险文案和问题控件。对可用前台按钮做可撤销聚焦，沿用选择保护，无遮挡再尝试 |
| `src/features/tasks/PlanWindow.vue` | 合并分支的捕获和原生拖动清理与主线尺寸、键盘和复位路径，读取损坏或禁用的浏览器存储时使用默认尺寸 |
| `src/workspace/PlanActions.vue` | 撤销旧路径。由 `application/commands/usePlanRequest.ts` 管理并发、提前通知、保留状态和超时，`domain/planPrompt.ts` 生成指令，`features/tasks/PlanActions.vue` 提供再生成确认和显示 |
| `src/workspace/TaskProgress.vue` | 撤销旧路径。由 `application/queries/taskDetails.ts` 负责同作用域的迟到和失败处理，`features/tasks/TaskProgress.vue` 绑定尺寸、详情和刷新 |

自动合并仍逐项检查。包含 InteractionOptions、interactionFocus、TaskPlan、两处全局样式、domain/session、生成类型、新增 planSize、商业 UI 版本断言和五个工作台文件。新增尺寸存储移入共享浏览器层。保留旧版额外测试和主线的结果断言，逐处核对因产品更新而改变的期望。后端共五个文件和三份测试，OpenAPI 新增可空字段，事件契约未另增方法。后端限制为最多 500 阶段、单项 4,096 字符、总长 200,000 字符，拒绝无效或部分清单。主线副本构建及其原预算通过，计划相关 Python 测试 41/41。预演的暂存区中后端、三份测试、正式清单、OpenAPI、生成类型与主线无差异。

```bash
git merge-base e3ed4906 da458a80
git log --first-parent --oneline 96bfb982..da458a80
git diff --stat 96bfb982 da458a80
git diff --exit-code d2da14d9 da458a80 -- frontend backend tests scripts docs/api-v2.json
git rev-parse da458a80:frontend da458a80:backend da458a80:docs/api-v2.json da458a80:docs/product-inventory ff327502:rust
```

## FE11.4 正式合并与增量适配

2026-12-28，第一父提交 `5a3c971f`，第二父提交 `da458a80`。上表七处冲突逐项处理。四个已撤销的入口保持删除，主线改动转到[分层后的所有者](frontend-architecture.md)。暂存区与主线逐项比较后端、三份计划测试、清单、OpenAPI、事件契约及生成类型，另在主线私有副本重新导出、兼容性检查和生成前端类型，结果一致。没有更改产品版本或发布服务。

| 行为 | 实现和验收边界 |
| --- | --- |
| 尺寸、摘要、折叠 | [尺寸](../../rust-frontend/src/shared/browser/planSize.ts)仅保存手动选择，自动受限不改偏好。边缘拖动、失去捕获、键盘、复位、窄屏、外层当前阶段与八个独立展开状态见[组件测试](../../rust-frontend/tests/tasks/stages.test.mjs)和[工作台](../../rust-frontend/tests/workspace/task-progress.mjs)。 |
| 方案和计划 | [模式](../../rust-frontend/tests/tasks/modes.test.mjs)按新契约检查四种按钮文字、轮次、提前通知、过期或空列表无法确认、结束重读不多发。保留 FE10 关于讨论回复早于写回执的处理。只在主动确认后重新生成。临时详情失败保留原记录，拒绝访问清空。新旧阶段编号与状态、重复上报、500 阶段和 60 秒重读另在[计划工作流](../../rust-frontend/tests/workspace/plan-mode.mjs)与后端断言检查。 |
| 选中与审批 | [列表](../../rust-frontend/tests/workspace/session-selection.mjs)和[快捷操作](../../rust-frontend/tests/workspace/session-actions.mjs)覆盖置顶、批量、高对比、编辑、组字、长按和卡片移交。新增 R11 见下。 |
| 加载和体积 | 首次访问计划工具、目标、子智能体各自计算相对启动及工作台的传递依赖增量，禁止连带加载同级页面和释放弹窗。首次激活各自保留原组合 52,500 原始字节、20,150 传输字节上限。保留各原分块和总量上限。在大块中复用高频属性名，构建测试检查访问器、方法接收者、可选链及同名绑定。[失败用例](../../rust-frontend/tests/tasks/agent-assets.test.mjs)发现立即失败的 modulepreload 会与 import 重复请求，共享设置端口在 WebKit 也会重复预载。任务区域脚本由 import 发起，保留样式和其他依赖，三内核各 5/5。 |

**R11 P1，W18-561、563、565、567。** 待处理索引先到，关闭审批后用快捷按钮再次打开再按 Esc。H052/H080 晚到时，排序把待办行移至首位，Vue 移动 DOM 节点，快捷按钮失焦。Chromium 主线和合并版各重复 64 次，在 1 次、2 次观察到问题。挂起西侧目录后，两个版本均稳定复现。保留待办优先排序。在 [sessionListStore](../../rust-frontend/src/features/catalog/sessionListStore.ts) 仅当原按钮仍在同一列表且焦点已落到 body 时尝试复位。[定序回归](../../rust-frontend/tests/workspace/interaction-focus.mjs)同时核对已转入搜索框时焦点不动、无交互写入。

### 需由主线处理的清单冲突

`da458a80` 的 [W19 定义](../product-inventory/interactions/W19.jsonl)中，W19-027、028 要求 Shift 加方向键调节尺寸。同一桌面条件下 W19-491、495、499、503（F18-011）仍要求按 24 像素移动。主线与本分支的 [PlanWindow](../../rust-frontend/src/features/tasks/PlanWindow.vue) 均以普通方向键移动，Shift 组合调整尺寸。归档 paths-mid-remark.test.mjs 的 Shift+↑ 断言实际 top 为 60，原预期 36。保留原检查和当前主线交互，按冲突单列四个编号。建议主线同步细化四向键盘的结果、是否记忆尺寸和约束边界。

### 阶段证据

- 初版原预算超限，调整加载边界并减小重复代码。阶段末锁文件干净构建 HTML SHA-256 `914e1dc3fa573c5299d9d246fdad344e7d3cbaedf0f9cdc343f3762d53449056`。JS/CSS 共 1,888,237 原始字节，干净产物 3,355,411 字节。首次计划、目标、子智能体各 17,292、18,922、15,172 传输字节。登录和正文存储分别仅余 66、17 字节，后续改动须继续实测。
- 修复 R11 前构建 `c4bc7f03`（HTML SHA-256 前缀）共 233 例，Chromium 232 通过、1 失败，Firefox、WebKit 各 232 通过、1 项 Chromium CDP 跳过。包含以下六份工作台用例、任务组件和交互版本校验。R11 修复并追加两个回归后，三内核各重跑 session-actions 和 interaction-focus 35/35。最终整套结果按 FE11.7 独立记录。
- 类型、Prettier、架构 10/10、411 个源文件、身份 16 处 18 次、目录与阅读位置 159/159、构建依赖 4/4、完整构建预算通过。阶段中另通过领域 63、交互 81、运行时 46、资源 12、夹具资源 3、交互复审 34、交互变化 16、HTTP 15、身份协调 11。Ruff 检查及格式通过。验收工具 87/87，矩阵入口 43/43，存在重叠，分别计数。
- [历史输入还原](../../scripts/frontend_acceptance/fe11_snapshot.py)将差异字段与当前输入合成原始 60 份输入表，按 Git 确认每个字节及 7,158 行原进度。历史档案、当前清单和历史进度前缀各有独立摘要。旧行号以原文件和上下文核验，断言失配须单列迁移。[当前核对](../../scripts/frontend_acceptance/fe11_current.py)逐号比较修改记录、后继及映射。此时 FE11 当前进度为空，50 项增量均待候选验证。历史统计不计入本轮。

```bash
git diff --exit-code da458a80 -- backend docs/product-inventory docs/api-v2.json docs/events-v2.json frontend/src/generated-api-v2.ts tests/test_plan_history.py tests/test_plan_proposals.py tests/test_plan_workflow.py
python3 -B scripts/frontend_acceptance/fe11_snapshot.py --git
python3 -B scripts/frontend_acceptance/fe11_current.py --delta --jsonl
npm --prefix frontend run test:matrix
npm --prefix frontend run quality:types
npm --prefix frontend run quality:architecture
npm --prefix frontend run test:auth-inventory
npm --prefix frontend run format:check
npm --prefix frontend run build
npm --prefix frontend run quality:budget -- --full
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine node --test --test-concurrency=3 frontend/tests/workspace/{plan-mode,task-progress,interactions-settings,session-actions,session-selection,interaction-focus}.mjs frontend/tests/tasks/*.test.mjs frontend/tests/commercial-ui/interaction-version.test.mjs
done
```

## FE11.5 权限、状态与交互整改

[整改表和复现命令](frontend-fe11-repairs.md)从合并提交 `036e306e` 继续验证 R01 至 R06、R11 至 R15。逐项区分有效撤权、迟到的旧代次拒绝、普通切换和短暂离线，补充等待审批期间用户已移焦和全页刷新后重试的反例。类型、架构、身份、构建预算与三内核专项通过。仍有浏览器存储同时失效的边界。主线产品清单、Python 后端、契约及生成类型保持与 `da458a80` 相同。

## FE11.6 架构、输入失效和证据完整性

在 `e48f9b49` 上核实 R07 至 R10，修复两处类型依赖环，增加运行时与类型环检查，将行菜单状态和操作可用性移入目录模块。补充独立构建、键盘、滚动、组件卸载和旧用例重放检查。回归中新发现 R16，目标和会话标识不变时，目录与控制的配置版本错位可能允许旧文件选择继续上传或丢失新输入。已按两种读取先后顺序修复。R17 补足测量遗漏，R18 区分审批就绪和待核对两个键盘焦点状态。详情见[整改表与复现入口](frontend-fe11-repairs.md#fe116-架构交互和验收工具)。

新增的原预期对照和四组服务测试按各自运行条件保留。旧分支修订与主线原定义有差异时需要分别判定。当前进度仍保留原始 7,158 行历史，逐项新记录在冻结候选完成后写入。

## FE11.7 三内核回归与候选冻结

[分套件复验记录](frontend-fe11-candidate.md)和[补修表](frontend-fe11-repairs.md#fe117-首轮回归后补修)保留 `bef2b7d7` 的 34 个失败、7 个跳过及独立复现。2026-12-29 冻结 R19 至 R23 的前端，复核未放宽的构建预算、身份预算、架构和实际 DOM 结果。归档定义与主线当前行为有差异的断言原样保留。候选冻结后以独立副本重新执行全套。

第二轮 `34380fa0` 的三内核完整输入与 [33 个未通过项](frontend-fe11-second.jsonl)已经核对，原失败保留。第三轮冻结 R24 至 R27，覆盖设置、教程、操作历史、会话任务、菜单编辑的资源故障恢复。独立检查运行时清理、焦点、401 和大清单边界，详见[补充回归](frontend-fe11-candidate.md#第三轮冻结前)。

第三至第五轮各保留 6,429 个输入的摘要和例外，见[候选复验](frontend-fe11-candidate.md)。第四轮后补修目录、正文、审批、发送和撤权。第五轮 `e6015c02` 复验后，`95b2ecf3` 修复手势与 Home 同时发生时的尺寸复位。`0cf55933` 留存原结果并修订测试时序。`0d716125` 修复跨计划及目标分区的请求锁、确认和取消时机。[R45 和 R46](frontend-fe11-repairs.md#fe117-第五轮补修)有反例、边界和复验命令。

### 当前验收以新版设计为准

2026-12-29 用户确认按新版设计执行。以 `da458a80` 的变更定义和 `d2da14d9` 产品树为依据。旧版断言按原提交复跑，保留差异。当前功能判断使用独立的新版结果检查。

- 审批详情尚未到达时先显示核对条。可用的前台审批优先聚焦同意本次，用户主动移动、输入或组字时保留原操作。W18-566 旧版的展开按钮焦点可经 Shift+Tab 返回。W18-567 仍检查用户主动移开后不被抢回。只聚焦，不产生决定或写入。
- 浮窗普通方向键移动，Shift 加四个方向键改变宽高，步长 24 像素。按 [四向断言](../../rust-frontend/tests/tasks/stages.test.mjs#L257)核对尺寸、右边界、顶部和逐次存储，Home 恢复。W19-491、495、499、503 与新版冲突，单列为清单待主线核订。
- Plan 模式生成或更新方案，普通模式生成或更新计划，按本轮有效上报核对。打开的普通行和置顶行保持高亮，批量选择单独呈现。

## FE11.7a 手机浮窗及偏好恢复

2026-12-29 再次获取主线，新增产品 `6cf115d1` 与清单 `9b68fa97`。本次覆盖 6 F、12 W，累计 7 批 20 F、62 W。以 `670307ed` 为第一父提交正式合并。产品清单、Python 服务和 v2 契约逐树对齐主线。同步带入的主线交接描述只适用于主线，前端分支没有部署。

- 预演出现三处冲突。旧 InteractionDock 已由 features/interactions 接替。保留 ResizeObserver 上报的纯像素高度，在 [workspace-ui.css](../../rust-frontend/src/workspace-ui.css) 合并实测高度和上移距离。W18-584 至 587、603 至 605 和 F22-037 覆盖键盘、窄屏和列表。作答展开时卡片已回到底边，初版仍按高屏多留 56 像素，新版同时取消这部分留白。没有卡片时不加上移量。
- W09-096、097、100、104 和 W22-094 涉及的偏好读取由 [preferencesStore](../../rust-frontend/src/features/catalog/preferencesStore.ts) 管理。首读只短暂等待排序，15 秒超时后等 2 秒补读一次。预演复现三个异常，补读期间重隐藏已展示行，临时置顶、混合重排后仍排队补读。现使用已记录的修订避免重复隐藏，只取消此次操作触及目标尚未触发的计时器。保留主线身份核验、写入和失败边界。旧 preferences.test.mjs 在 5.3 秒主动断开并在 8 秒内找超时提示，三核仍红，不作为新版超时通过证据。
- Vite 与预算脚本合并时保留分支依赖图和原上限，增加主线偏好分包的双限。目录操作移到 useCatalogActions，纯排序计算留在 sessionOrder。分包首版测得原始体积 1,450,562 / 1,449,521，工作台完整依赖 201,001 / 200,000。复用属性名并按需加载问题控件后分别为 1,446,596 和 199,867，偏好包 4,602 / 5,000 原始字节、2,267 / 2,300 gzip 字节，cleanDist 3,363,527 / 3,400,000。
- 按需加载的第一版 Chromium W18-356 至 369 曾在题卡出现时读到 0 个选项。修订 [PendingCard](../../rust-frontend/src/features/interactions/PendingCard.vue) 后，先给出等待或失败提示，题卡与选项一起出现，撤回后忽略迟到结果，审批独立显示。三个内核分别执行 mobile-interactions、session-preferences、question-editor 及 [模块加载专项](../../scripts/frontend_acceptance/fe11_editor_loading.mjs)，各 36/36。16 个工程入口通过，包括目录 230、交互 92、架构 11、矩阵 33 和工具 68。HTML SHA-256 为 `7e050bd3f92e8f7e354f507aeaaba3b518142a75f640faff18f1d9dae90779cb`。完整联验另计。

## FE11.8 四组联验与三核原始结果

2026-12-29。入口、二进制、场景与诊断见[服务对照](frontend-fe11-pairs.md)。第七轮的联验发现提问第一次点击无法直接作答。第八轮 `0f7d36ab` 以同步挂载修复 R48。后续两处实际功能补修分别是 [R49 和 R50](frontend-fe11-repairs.md#r49-p1-手机浮窗遮住正文末尾的实时执行开关)。不同提交的结果分列，失败不由后续的绿色用例抵销。

| 生产构建 | 运行口径 | 通过 | 失败 | 跳过 |
| --- | --- | ---: | ---: | ---: |
| [第七轮](frontend-fe11-seventh.jsonl) `b0d28770` | 历史与工作台，三核 | 6372 | 56 | 7 |
| [第八轮](frontend-fe11-eighth.jsonl) `0f7d36ab` | 同上 | 6394 | 34 | 7 |
| 第八轮 Chromium | 历史 1456，工作台 689 | 2133 | 12 | 0 |
| 第八轮 Firefox | 同上 | 2131 | 11 | 3 |
| 第八轮 WebKit | 同上 | 2130 | 11 | 4 |

[分组复算](../../scripts/frontend_acceptance/fe11_partition.py)以每核 215 个历史模块及 67 个工作台模块为全集。验证每份快照、日志摘要、题名、注册位置和原进程退出码，拒绝重复、漏项和用补跑替换首轮。相对第六轮每核新增 2 题。存档保存每组清单、时间、散列及逐条异常。命令采用 `--frontend`、`--commit`、全新 `--output` 和所有首跑目录，写出后有任何失败或跳过均以 1 退出。私有日志不入库。数字是测试次数，同一编号可对应多个条件。

第八轮 34 次失败都在历史组。

- 12 次计划工具、6 次当前会话底色、3 次偏好读取时间。前两类原题继续要求 Shift 移动、计划旧文案或按钮条件，以及取消选中行高亮。超时原题只等待 8 秒，现行读取限时为 15 秒且会补读一次。新版条件详见 FE11.7 和[偏好补证](frontend-fe11-mobile.md)。
- 6 次 H114 冲突后更换账号。旧预期要求保留原绑定的投影，R38 对失效绑定撤下旧行。3 次配置修订后的账号字段和 1 次即时重开后的编辑框取样，另以真实门控响应核对过渡和最终恢复。不能据此假设其他设备的恢复都成功。
- 3 次手机执行开关点击确实被浮窗挡住。第九轮在同一原题以及触摸上下沿测试中复核。三核第八轮工作台没有失败。Firefox 和 WebKit 各 3 个通知或选择场景、WebKit 的 1 个输入场景保持原跳过。
- 核对可归号的成功结果时，原失败文件不提供通过证明。单独跑未受影响的模块。对照历史题组按题名、登记位置和原失败条件审核 179/183 与 20/22 的独立补跑。第八轮另外每核跑 23 组入口，其中 Chromium 的双设备回执组一次读取预检响应体时浏览器已释放内容，原六题整组复跑通过。该次异常独立于表内 6435 题。分页专项每核 7 个编号，逐次重读与原始摘要一致。

## FE11.8a 新版交互的补修

第九轮 `9a6b3eb9` 恢复移动端正文末尾可操作性。第十轮 `a739f687` 在同一审批从详情收起时保留空输入框焦点。沿用审批首次可用时聚焦同意、用户输入保护和移动端浮窗上移规则。两轮分别保留旧测试、原页面与补充断言，均从干净检出重建并逐文件比较 dist。

- 两轮分别三核运行原工作台交互 9 个模块，各 114/114。历史正文点击模块各 9/9。第十轮额外核对审批输入、焦点循环、同步题卡和手机末端，三核各 14/14。附加入口通过交互性能、操作延迟与身份启动基线的 Chromium 测试。
- [第九轮入口](frontend-fe11-runtime-ninth.jsonl)和[第十轮入口](frontend-fe11-runtime-tenth.jsonl)分别保留 Python 源码、Python 单文件、Rust 单文件的三核输出。每轮 9 次，每次 46 个检查点。第十轮干净单文件 33694312 字节，SHA-256 为 `af09bf35232636bd6aee536562b92463bdc8c9b449c6524685b74b96e9e2ca1e`。仅用于隔离核验。
- 这两轮只追加受影响场景和工程门禁。表内的 6435 题和四组完整联验均保留原提交归属。

## FE11.9 固定工作量的性能与资源检查

[第五轮](frontend-fe11-performance.md)和[第八轮](frontend-fe11-performance-eighth.md)分别保留构建、负载、输入、原始数值、离线核验与复跑命令。两份离线核验均完成。按用户要求取消长稳，F24-110 没有时长结论。

- Chromium 同机交替测量 2,000 行目录，主线和八号拖动的行布局读取分别为 212,000 和 80 次，帧间隔 P95 分别为 993.9 和 40.4 ms。八号仍有 36,146 个元素，四次拖动一次长任务。首屏和大目录继续关注渲染规模。
- 桌面、模拟触摸各 60 次切换和 100 次普通发送，另各一次结果未知。八号未出现重复发送、漏气泡或阅读跳转，监听器和定时器首末无净增。强制回收后的堆仍增加 430,556 和 487,328 B，低于门槛。固定工作量不能排除持续增长。
- Python 合成顺序遍历 1,000 个目标与线程组合，2,000 次正文读取，结束时活动连接和用户监听清空。第十轮另过原构建预算，JS/CSS 原始 1,884,007 / 1,897,000 B，完整产物 3,343,959 / 3,400,000 B。没有放宽限制。

## FE11.10 分支结论

2026-12-29，主线产品 `6cf115d1`、清单 `9b68fa97`。合并提交 `036e306e` 和 `b0d28770`。前端源码最后修改于 `a739f687`，之后仅涉及验证与记录。主线与分支的 Python 服务、契约和清单一致。未发布，未操作真实会话。

**建议暂缓合回主线。** FE0 至 FE10 已形成可复用的会话、协议和功能模块，分层有效。原有整体验收结论需要收窄到其实际证据。新版功能已接入，重构分支仍有以下边界。

1. [独立复审](frontend-fe11-review.md)与[整改记录](frontend-fe11-repairs.md)按 R01 至 R50 整改 50 组事项，含 P0 13、P1 23、P2 12、P3 2，包含证据工具和测量缺口。撤权、换绑、迟到响应、草稿与审批隔离等已补专项验证。架构检查覆盖 414 个源文件和 11 个检查用例，未发现适配层外的直接请求导入。两处类型环已消除。SessionWorkspace.vue 仍有 2,605 行，多条初始化及回调链在同一工作台中，后续按稳定的功能边界逐步拆分。
2. [最新编号复算](frontend-fe11-coverage.md)覆盖 1,442 F、7,152 个生效 W 与 6 个旧号的后继。合成范围通过 4,344，部分 2,677，静态 117，明确差距 14。对旧清单的五处定义分歧单列，未改主线定义。第十轮工程检查包括类型、格式、身份预算、架构、领域、组件、构建、预算和性能。最终台账核对通过，验收脚本单测 239 项，矩阵入口的两组 33、152 项，均不相加作独立用例总数。
3. [服务联验](frontend-fe11-pairs.md)和[三核首跑](#fe118-四组联验与三核原始结果)仍有失败与跳过。第十轮按受影响范围补测。需在同一最终产物重跑完整矩阵，排查 Firefox 附件、WebKit 父窗口退出、异步关闭同步及断连恢复的偶发失败。主线还需核订旧判据，Rust 需补新版计划、布局偏好与游标能力。实体设备、真实业务和长时间运行未验证。没有据此授予可发布或双后端等价结论。
