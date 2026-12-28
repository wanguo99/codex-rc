# FE11 问题整改与回归

[合并前复审](frontend-fe11-review.md)保留原始反例、编号与严重性。[版本记录](frontend-fe11.md)说明基线与冲突。这里记录从合并提交 `036e306e` 开始的变更，位置均相对 `frontend/src/`，测试使用临时身份、会话、目标和独立浏览器上下文。

## FE11.5 权限、状态与交互

| 问题与关联范围 | 修复位置及判断依据 | 复验结果与边界 |
| --- | --- | --- |
| R01 P0 · W08-033 至 035，W12-217、226、228 至 230、233 | `application/queries/{workspaceRefresh,readingSync}.ts`、`workspace/runtime/workspaceInvalidation.ts`、`workspace/{transcriptStore,readingPositions}.ts`。H045 成员消失、H052/H070 拒绝或会话拒绝时取消待保存、排队及晚到的写入资格。已发请求仍持有串行锁，旧结果无法释放替代写入或恢复旧值。普通离线保留定位，只有账号及非空配置版本相同的历史槽可跨代继承 | [读写时序](../../frontend/tests/reading-positions.mjs)和[浏览器](../../frontend/tests/workspace/personal-sync.mjs)检查实际 H102/H103 请求及修订，覆盖异目标同号会话、延迟偏好、未派发重试、正常切换、配置及账号变化。已发请求只能禁止重放，客户端不能撤销服务已接收的写入 |
| R02 P0 · W18-712、652，W12-199 | `features/catalog/{useCatalogCoordinator,sessionPaginationStore}.ts` 与 `application/interactions/pendingIndex.ts`。阻塞拒绝前的目录读取，H091 拒绝后放行。以前旧 H080 会把移除的行放回来。现按目标失效在途读取、取消同代分页和索引，拒绝通知留到新一轮核验 | [拒绝与复核](../../frontend/tests/workspace/interaction-denial.mjs)断言 403、404 下旧行不重现、新读取成功后恢复，其他目标可独立完成。[分页测试](../../frontend/tests/session-list-store.mjs)另测取消与续页 |
| R03 P0 · W15-178、186，W09-121、123，W02-037 | `shared/browser/rowDrag.ts`、`SessionRow.vue`、`features/composer/PromptPicker.vue`。拖动预览附在 body，弹层关闭或组件卸载后仍会存活。第一次修复后 Firefox 重连替换提示词库时仍可重现。现在将指针、动画、预览随所属行、弹层或模板集合释放 | [拖动生命周期](../../frontend/tests/workspace/drag-lifetime.mjs)在按住期间关闭、换账号、重连重绑，检查预览、排序样式和占位清零，无错误输入或重排。覆盖合成指针，实体触摸设备另列 |
| R04 P1 · W17-086、125 | `workspace/transcriptStore.ts` 的 forget 同步撤回选中作用域的输入核实，缓存和本地气泡共用此状态。H086 丢失控制时禁止继续展示原失败气泡 | [发送边界](../../frontend/tests/workspace/delivery-boundaries.mjs)覆盖 403、404 和失去附着，核对历史仍可见、重新核实后草稿与失败气泡可恢复、发送次数不增加 |
| R05 P1 · W18-660、795 | `pendingIndex.ts` 只给先前完整的索引标明保留来源。`features/interactions/useSessionInteractions.ts` 允许其维持红点，回答仍需当前完整快照。直接提供的未核实数据不能增加或清掉红点 | [索引](../../frontend/tests/interaction-state.mjs)覆盖重复断线、失败、成功、撤权、同代旧结果和新请求。[原组件反例](../web-feature-inventory/tests/decisions-store.test.mjs)原断言通过 |
| R06 P1 · W20-015 至 020、W12-278 | `features/models/StatusStrip.vue` 让 DOM 和尺寸变化共用逐帧测量，折叠前不让次行挤入下一行。避免迟到额度改变消息区滚动结果或每次变更同步测量 | [原页面几何测试](../web-feature-inventory/tests/paths/paths-mid-geometry.test.mjs)复测帧与释放。窄屏实际 Python ASGI 配合合成目标，按下查找时交付额度，三内核核实布局及查找 |
| R11 P1 · W18-561、563、565、567 | [FE11.4](frontend-fe11.md#fe114-正式合并与增量适配)已在 `features/catalog/sessionListStore.ts` 修复目录排序导致的审批回焦丢失。主线也能复现 | 继续运行快捷操作、焦点保护和审批卡切换，保留用户自主焦点 |
| R12 P1 · F22-034，W08-048、116 至 118 | `354417a1` 后，同一批目标的目录更新会改变目标临时次序。达到下拉阈值后刷新两个目标，手势被误判为筛选变化。`features/catalog/sessionCatalogStore.ts` 现保留末次槽位并一次移除该目标所有旧代次。只替换首个旧槽的试验留下了另一个旧代次，已舍弃 | [保持下拉](../../frontend/tests/workspace/catalog-refresh.mjs)检查刷新前后可见状态、松手前零写入、松手后两目标各一次，以及扫描完成。保留筛选变化时的取消路径。另测多代次撤权后没有旧投影 |
| R13 P1 · W02-028，F02-020 | `browserLogin.ts`。返回前台后认证 GET 成功，重复写入同一设备标识被 History 限流会误报离线。仅跳过写入相同非空标识，保留重新认证、设备替换及清理逻辑 | [前台恢复](../../frontend/tests/workspace/read-recovery.mjs)在三个内核各从 0/1 到 1/1。验证 200、身份有效、遮罩解除和草稿保留。另跑多标签及退出 |
| R14 P1 · W18-567，关联 276、278、555 至 557、565、566 | `features/interactions/{useDockFocus.ts,InteractionDock.vue,InteractionPanel.vue}`。阻塞 H091，点击快捷入口，临时核对条拿到焦点后手动移至搜索按钮。审批首次挂载的即时监听会抢先聚焦，绕过原手动请求的焦点检查。对应卡首次加载由手动请求路径判定，后续可用性和正常自动提醒继续观察 | [审批专项](../../frontend/tests/workspace/interaction-focus.mjs)记录 focusin，核对等候中移走与留在原处、编辑区选区、点击或键盘预览、零提交。主线和合并后修复前各 15/18，三个内核各失败相同一项。修复后 18/18 |
| R15 P0 · W08-032、034，W12-228 | `features/catalog/useCatalogCoordinator.ts`。在第二代连接挂起 H052 或 H080，收到第三代 WSS 后返回第二代的 403，曾误清草稿和待存位置。拒绝在提交清理前再次检查已知代次。保留首次无代次拒绝处理和 401 登录失效 | [目录时序](../../frontend/tests/session-list-store.mjs)覆盖活动、本页、续页、索引重核等待、手动分页与首次读取。[跨代实测](../../frontend/tests/workspace/personal-sync.mjs)比较 H052/H080、H070 迟到拒绝及 503，在读取偏好成功后检查原草稿内容，只有重新核实的第三代收到一次原标记，业务命令和回答均为零 |

### R01 的补充反例

- 浏览器限流导致 `history.replaceState` 被拒时，在同一页面重新挂载和整页刷新曾分别恢复旧 pending 标记。一次最多处理当前 32 个槽，失败期间只在本页签 `sessionStorage` 暂存本应用生成格式的随机变更号，不写入账号、路径、会话、阅读值或本地持久存储。历史槽修复成功即移除标记。正常未派发的待同步值整页刷新后仍只发送一次。旧数据的变更号缺失或格式不符时，以及两种浏览器存储同时拒绝时，只能保证当前文档的内存防护，不能保证跨整页恢复。
- E1 的待同步项经 E2 同账号同配置重连，首次 H108 收到 403/404，E3 重开。第一次修复只回收 E2，三内核分别在两种状态下仍观察到一次旧 PATCH。现复用读取迁移条件回收可继承的旧项，保留不同账户、修订或会话的隔离。另测首次 H102 拒绝、并发滚动和正常继承。
- WebKit 27.2 [原生限流实验](../../frontend/tests/reading-history-webkit.mjs)在独立上下文触发原生拒绝，再等限流结束，检查有无旧 PATCH。固定失败注入、原生实验与服务端联验分别记账。
- W08-034、W12-228 的 H080 保存会话搜索曾只丢弃定位，被拒绝的输入草稿与阅读重试还在。现对自动重开和已卸载定位使用同一拒绝回调，核对信号、目标代次、选中范围、账户与配置。地址查空只清定位，503 等待重查。拒绝保持 1,150 毫秒，检查原请求后至多再核实一次、同一目标的其他行撤下、其他目标保留、重新授权无旧 H103 和草稿入口。三核各由 0/2 至 2/2。[导航单测](../../frontend/tests/navigation.mjs)补测延迟期间换账号、换代和配置变化。

### 共享条件与预算

- 将五处相同的可管理在线目标选择收拢到 `domain/environment.ts` 的 `onlineManagedTarget`。调用方仍分别验证代次、线程和操作资格。`adapters/v2/requests.ts` 统一核对目标和代次，`directories.ts` 的两个目录入口共用游标前进检查。保留原错误类型与消息。
- 移除时间线重复核实状态和卸载时的二次刷新，监听器通过同一生命周期信号释放。退出路径只加载浏览器清理函数，完整同步逻辑留在工作台。生产构建仅为高频的四个固定属性生成共享字面量，保持公开键名、调用接收者与求值次数。[构建测试](../../frontend/tests/build-dependencies.mjs)比较压缩前后语义，验证可选访问、私有字段、标识符冲突和源码映射开关。

### FE11.5 复验结果

2026-12-28，从 `036e306e` 开始。4 组 P0 为 R01 至 R03 和 R15。7 组 P1 为 R04 至 R06 及 R11 至 R14，其中 R11 在 FE11.4 已修复。本节的“修复”限定上表条件，逐号状态需用冻结候选和配对服务重新判定。

- 工作台分两批运行，同一个构建。各内核原批 119/119，增加迟到响应追验后整份 personal-sync 31/31，重复题名 27 个，合计各 **123 个不同题名**。无跳过。Chromium、Firefox、WebKit 各另跑多标签和退出两个入口、历史组件与几何 30/30、窄屏 ASGI 额度三项断言。WebKit 原生实验 1/1，观察到两次拒写，等待 7,007 毫秒后复核。键盘、指针、触摸及视口均由浏览器驱动。
- TypeScript 严格检查、Prettier、架构 10、构建依赖 4、领域 63、会话和导航 194、交互 84、运行期 48、恢复 17、身份协调 11、HTTP 15、资源 12 均通过。身份预算 16 处 18 个调用或引用。Chromium 固定身份基线和交互性能通过。独立试验维持 H080、H052、H070 拒绝各 4.2 秒，三个内核均各读一次，目标撤下、对端保留，无回答。
- 干净安装构建的 index.html SHA-256 为 `608bf41a30dae91687feb2520b8458c93c488105f4c26f6b6c6b500d60ae36f7`。全预算通过。`workspaceWithControllers` 196,460 / 200,000 字节，`transcriptStore` 8,690 / 8,700 字节，`nonTerminalWithoutTasksRaw` 1,449,054 / 1,449,521 字节。后两项余量较小，未改动上限。

### FE11.5 复现入口

在有锁定依赖、浏览器和项目虚拟环境的独立前端副本执行。构建和浏览器原始日志不进入版本库。历史重放的挂载适配只作用于一次性副本，对应工具在 FE11.6 记录。

```bash
export PYTHONPATH=backend:tests:scripts
for task in test:runtime test:session-list test:interactions test:build-dependencies quality:architecture quality:types test:auth-inventory format:check test:domain test:http test:assets test:recovery test:auth-coordinator build; do
  npm --prefix frontend run "$task" || exit 1
done
npm --prefix frontend run quality:budget -- --full
npm --prefix frontend run test:auth-baseline
npm --prefix frontend run test:interaction-performance
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  node --test --test-concurrency=2 frontend/tests/workspace/{interaction-denial,personal-sync,delivery-boundaries,drag-lifetime,prompt-library,catalog-refresh,catalog-paging,interaction-focus,session-actions,read-recovery,directory-browser,directory-picker,catalog-search,session-scope,pending-lifecycle}.mjs
  node --test --test-concurrency=1 frontend/tests/{tab-sessions,logout}.mjs
  .venv/bin/python -B scripts/frontend_acceptance/find_quota_pair.py --narrow
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --jobs 2 --conditions --cases --match decisions-store.test.mjs,reading-reader.test.mjs,paths-mid-geometry.test.mjs
done
(cd frontend && PLAYWRIGHT_BROWSER=webkit node --test tests/reading-history-webkit.mjs)
```
