# FE11 问题整改与回归

[合并前复审](frontend-fe11-review.md)保留原始反例、编号与严重性。[版本记录](frontend-fe11.md)说明基线与冲突。这里记录从合并提交 `036e306e` 开始的变更，位置均相对 `frontend/src/`，测试使用临时身份、会话、目标和独立浏览器上下文。

## FE11.5 权限、状态与交互

| 问题与关联范围 | 修复位置及判断依据 | 复验结果与边界 |
| --- | --- | --- |
| R01 P0 · W08-033 至 035，W12-217、226、228 至 230、233 | `application/queries/{workspaceRefresh,readingSync}.ts`、`workspace/runtime/workspaceInvalidation.ts`、`workspace/{transcriptStore,readingPositions}.ts`。H045 成员消失、H052/H070 拒绝或会话拒绝时取消待保存、排队及晚到的写入资格。已发请求仍持有串行锁，旧结果无法释放替代写入或恢复旧值。普通离线保留定位，只有账号及非空配置版本相同的历史槽可跨代继承 | [读写时序](../../rust-frontend/tests/reading-positions.mjs)和[浏览器](../../rust-frontend/tests/workspace/personal-sync.mjs)检查实际 H102/H103 请求及修订，覆盖异目标同号会话、延迟偏好、未派发重试、正常切换、配置及账号变化。已发请求只能禁止重放，客户端不能撤销服务已接收的写入 |
| R02 P0 · W18-712、652，W12-199 | `features/catalog/{useCatalogCoordinator,sessionPaginationStore}.ts` 与 `application/interactions/pendingIndex.ts`。阻塞拒绝前的目录读取，H091 拒绝后放行。以前旧 H080 会把移除的行放回来。现按目标失效在途读取、取消同代分页和索引，拒绝通知留到新一轮核验 | [拒绝与复核](../../rust-frontend/tests/workspace/interaction-denial.mjs)断言 403、404 下旧行不重现、新读取成功后恢复，其他目标可独立完成。[分页测试](../../rust-frontend/tests/session-list-store.mjs)另测取消与续页 |
| R03 P0 · W15-178、186，W09-121、123，W02-037 | `shared/browser/rowDrag.ts`、`SessionRow.vue`、`features/composer/PromptPicker.vue`。拖动预览附在 body，弹层关闭或组件卸载后仍会存活。第一次修复后 Firefox 重连替换提示词库时仍可重现。现在将指针、动画、预览随所属行、弹层或模板集合释放 | [拖动生命周期](../../rust-frontend/tests/workspace/drag-lifetime.mjs)在按住期间关闭、换账号、重连重绑，检查预览、排序样式和占位清零，无错误输入或重排。覆盖合成指针，实体触摸设备另列 |
| R04 P1 · W17-086、125 | `workspace/transcriptStore.ts` 的 forget 同步撤回选中作用域的输入核实，缓存和本地气泡共用此状态。H086 丢失控制时禁止继续展示原失败气泡 | [发送边界](../../rust-frontend/tests/workspace/delivery-boundaries.mjs)覆盖 403、404 和失去附着，核对历史仍可见、重新核实后草稿与失败气泡可恢复、发送次数不增加 |
| R05 P1 · W18-660、795 | `pendingIndex.ts` 只给先前完整的索引标明保留来源。`features/interactions/useSessionInteractions.ts` 允许其维持红点，回答仍需当前完整快照。直接提供的未核实数据不能增加或清掉红点 | [索引](../../rust-frontend/tests/interaction-state.mjs)覆盖重复断线、失败、成功、撤权、同代旧结果和新请求。[原组件反例](../web-feature-inventory/tests/decisions-store.test.mjs)原断言通过 |
| R06 P1 · W20-015 至 020、W12-278 | `features/models/StatusStrip.vue` 让 DOM 和尺寸变化共用逐帧测量，折叠前不让次行挤入下一行。避免迟到额度改变消息区滚动结果或每次变更同步测量 | [原页面几何测试](../web-feature-inventory/tests/paths/paths-mid-geometry.test.mjs)复测帧与释放。窄屏实际 Python ASGI 配合合成目标，按下查找时交付额度，三内核核实布局及查找 |
| R11 P1 · W18-561、563、565、567 | [FE11.4](frontend-fe11.md#fe114-正式合并与增量适配)已在 `features/catalog/sessionListStore.ts` 修复目录排序导致的审批回焦丢失。主线也能复现 | 继续运行快捷操作、焦点保护和审批卡切换，保留用户自主焦点 |
| R12 P1 · F22-034，W08-048、116 至 118 | `354417a1` 后，同一批目标的目录更新会改变目标临时次序。达到下拉阈值后刷新两个目标，手势被误判为筛选变化。`features/catalog/sessionCatalogStore.ts` 现保留末次槽位并一次移除该目标所有旧代次。只替换首个旧槽的试验留下了另一个旧代次，已舍弃 | [保持下拉](../../rust-frontend/tests/workspace/catalog-refresh.mjs)检查刷新前后可见状态、松手前零写入、松手后两目标各一次，以及扫描完成。保留筛选变化时的取消路径。另测多代次撤权后没有旧投影 |
| R13 P1 · W02-028，F02-020 | `browserLogin.ts`。返回前台后认证 GET 成功，重复写入同一设备标识被 History 限流会误报离线。仅跳过写入相同非空标识，保留重新认证、设备替换及清理逻辑 | [前台恢复](../../rust-frontend/tests/workspace/read-recovery.mjs)在三个内核各从 0/1 到 1/1。验证 200、身份有效、遮罩解除和草稿保留。另跑多标签及退出 |
| R14 P1 · W18-567，关联 276、278、555 至 557、565、566 | `features/interactions/{useDockFocus.ts,InteractionDock.vue,InteractionPanel.vue}`。阻塞 H091，点击快捷入口，临时核对条拿到焦点后手动移至搜索按钮。审批首次挂载的即时监听会抢先聚焦，绕过原手动请求的焦点检查。对应卡首次加载由手动请求路径判定，后续可用性和正常自动提醒继续观察 | [审批专项](../../rust-frontend/tests/workspace/interaction-focus.mjs)记录 focusin，核对等候中移走与留在原处、编辑区选区、点击或键盘预览、零提交。主线和合并后修复前各 15/18，三个内核各失败相同一项。修复后 18/18 |
| R15 P0 · W08-032、034，W12-228 | `features/catalog/useCatalogCoordinator.ts`。在第二代连接挂起 H052 或 H080，收到第三代 WSS 后返回第二代的 403，曾误清草稿和待存位置。拒绝在提交清理前再次检查已知代次。保留首次无代次拒绝处理和 401 登录失效 | [目录时序](../../rust-frontend/tests/session-list-store.mjs)覆盖活动、本页、续页、索引重核等待、手动分页与首次读取。[跨代实测](../../rust-frontend/tests/workspace/personal-sync.mjs)比较 H052/H080、H070 迟到拒绝及 503，在读取偏好成功后检查原草稿内容，只有重新核实的第三代收到一次原标记，业务命令和回答均为零 |

### R01 的补充反例

- 浏览器限流导致 `history.replaceState` 被拒时，在同一页面重新挂载和整页刷新曾分别恢复旧 pending 标记。一次最多处理当前 32 个槽，失败期间只在本页签 `sessionStorage` 暂存本应用生成格式的随机变更号，不写入账号、路径、会话、阅读值或本地持久存储。历史槽修复成功即移除标记。正常未派发的待同步值整页刷新后仍只发送一次。旧数据的变更号缺失或格式不符时，以及两种浏览器存储同时拒绝时，只能保证当前文档的内存防护，不能保证跨整页恢复。
- E1 的待同步项经 E2 同账号同配置重连，首次 H108 收到 403/404，E3 重开。第一次修复只回收 E2，三内核分别在两种状态下仍观察到一次旧 PATCH。现复用读取迁移条件回收可继承的旧项，保留不同账户、修订或会话的隔离。另测首次 H102 拒绝、并发滚动和正常继承。
- WebKit 27.2 [原生限流实验](../../rust-frontend/tests/reading-history-webkit.mjs)在独立上下文触发原生拒绝，再等限流结束，检查有无旧 PATCH。固定失败注入、原生实验与服务端联验分别记账。
- W08-034、W12-228 的 H080 保存会话搜索曾只丢弃定位，被拒绝的输入草稿与阅读重试还在。现对自动重开和已卸载定位使用同一拒绝回调，核对信号、目标代次、选中范围、账户与配置。地址查空只清定位，503 等待重查。拒绝保持 1,150 毫秒，检查原请求后至多再核实一次、同一目标的其他行撤下、其他目标保留、重新授权无旧 H103 和草稿入口。三核各由 0/2 至 2/2。[导航单测](../../rust-frontend/tests/navigation.mjs)补测延迟期间换账号、换代和配置变化。

### 共享条件与预算

- 将五处相同的可管理在线目标选择收拢到 `domain/environment.ts` 的 `onlineManagedTarget`。调用方仍分别验证代次、线程和操作资格。`adapters/v2/requests.ts` 统一核对目标和代次，`directories.ts` 的两个目录入口共用游标前进检查。保留原错误类型与消息。
- 移除时间线重复核实状态和卸载时的二次刷新，监听器通过同一生命周期信号释放。退出路径只加载浏览器清理函数，完整同步逻辑留在工作台。生产构建仅为高频的四个固定属性生成共享字面量，保持公开键名、调用接收者与求值次数。[构建测试](../../rust-frontend/tests/build-dependencies.mjs)比较压缩前后语义，验证可选访问、私有字段、标识符冲突和源码映射开关。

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

## FE11.6 架构、交互和验收工具

本阶段以 `e48f9b49` 为父提交。合并前的 R07 至 R10 主要涉及工程约束和测量可信度。旧结果继续按旧提交解释。下表的静态检查不授予产品通过。

| 问题及影响 | 实施内容 | 如何识别回归 |
| --- | --- | --- |
| R07 P2 · W17、W20、连接管理、行菜单 | `domain/usage.ts` 拥有额度恢复类型。`features/connections/useCredentialEditor.ts` 声明自己使用的操作回调。去除两处反向类型引用。[菜单协调](../../rust-frontend/src/features/catalog/useSessionQuickActions.ts)管理单个展开行、权限、偏好忙碌和迟到关闭，工作台只组装筛选条件和操作入口 | [架构检查](../../rust-frontend/scripts/check-architecture.mjs)在原运行时图后加入类型边，纯类型、运行时和 Vue 混合环各有失败样例。行切换、过期关闭、删除和改名仍由当前目录复核。工作台尚有较多初始化顺序和跨功能回调，本阶段未全面拆开 |
| R08 P2 · W24-205、W15-191、W03-078、107、W19-466 至 469 | [归属核对](../../scripts/frontend_acceptance/ledger_sources.py)按提交、源码范围、用例与实际检查核对。W24-205 仅纠正 `e61c8426` 的一处转录错误，指向当时的 `features/terminal/TerminalPane.vue:614`。保留原 JSONL。旧子智能体视图按原提交查 `useAgentView`，当前视图显式映射到 `useTaskView` | [历史反例](../../scripts/frontend_acceptance/test_ledger_sources.py)检查同名文件、越界、交换断言、条件、动态标签、服务与浏览器互换。[现行检查](../../scripts/frontend_acceptance/test_fe11_current.py)拒绝同名不同目录的落点。完整归因需要保留历史对象，浅克隆只跑无需历史的检查 |
| R09 P2 · W07-266、267，W15-178、179、191 | [边缘拖动](../../rust-frontend/tests/workspace/drag-steps.mjs)分别采集菜单的逐帧位移和提示词的每次移动，覆盖阈值处、内外两侧及短窗口。补充滚动保持、观察器释放和取消 | 菜单位移依次为 0、−8、−8、0、8、8、0 像素。提示词边缘内为每次 14 像素，边界和列表外为 0。中止后不能残留预览、拖动态或提交排序 |
| R10 P2 · W08-029、042，W12、W15 | [目录起点](../../scripts/frontend_acceptance/catalog-startup.mjs)分别验证两目标首次及事件刷新顺序，核实额度的首读和刷新、两次游标请求的状态。[历史注入](../../scripts/frontend_acceptance/fixtures.py)只在临时副本给旧装配补缺失端口，显式覆盖优先 | 保持原请求次序与断言，目录不再依赖页面刚可见的时刻。复跑 catalog、proof-early-batch、proof-mid-editor、proof-mid-read-state。异步组件的目标用量测试先等渲染再控制时钟 |

### 交互细节与历史变更

- [计划模式](../../rust-frontend/tests/workspace/plan-mode.mjs)新增回执与清单竞态、工具确认、对端换轮和逐项控制缺失的断言。等待控制恢复时检查请求次数、实际响应内容及草稿保留。W19-355、774、775、796 的阻塞和恢复均检查零意外写入。
- [编辑保护与拖动](../../rust-frontend/tests/tasks/modes.test.mjs)核对迟到的浮窗挂载不能抢走正在输入的焦点。可滚动页面上拖动调整手柄，检查页面位置、窗口尺寸和存储。Chromium 另用 CDP 注入触摸，Firefox 和 WebKit 仅覆盖合成事件及样式。未计入实体触屏。
- Firefox 复现 W19-052、055、640 至 642 的夹具在第三次读取创建前访问 `reads[2]`。[计划往返](../../rust-frontend/tests/tasks/stages.test.mjs)现在等实际请求出现，再要求读取顺序严格为计划、目标、计划，原展开、位置与零写入断言全部保留。
- 旧版 W19 专项 25 个文件共 183 题。主线改变了已有上次阶段的首次展开方式。[适配记录](../../scripts/frontend_acceptance/revisions.py)先检查上次阶段已展示且没有当前控制，再收起、检查仍挂载、重新打开并执行原检查。未改历史测试源文件。
- 四个历史失败题名中，两题涉及键盘移动，两题涉及请求锁定和只读提示。它们与清单中的四个旧键盘 W 的对应关系需要分别追踪。[局部回放](../../scripts/frontend_acceptance/fe11_history_replay.py)要求完整父运行的文件、题名、计数和失败位置吻合，然后仅对其余 179 个题名单独执行和验签。原失败继续保留。当前契约由专项结果另证，W19-491、495、499、503 保留主线定义冲突。

### 双后端证据的边界

[历史重放](../../scripts/frontend_acceptance/fe11_replay.py)保留每个后端、输入、内核的原断言集合。[重放审查](../../scripts/frontend_acceptance/fe11_replay_review.py)保留旧版本不同期望和失败原因。同一用例只在执行完整、对应断言集合一致且实际断言位置可复查时算复现。旧拒绝被新实现取代时需要新验证。

[现行配对](../../scripts/frontend_acceptance/fe11_services.py)独立运行双客户端、任务、偏好、账号及待办等输入，失败的场次不提取部分成功检查。验证了拒绝、缺口或者只读预检查时单列边界。涉及共享服务的结论见后续四组验收。

### R16 P0 · 目录和控制读取先后不一致

复核 W08-032、W15-005、101、108 至 110、209、211、W16-012、154、162、180、195、W17-002 的交叉情形。关联 F09-085、F21-045、F21-048、F21-049、F11-023、F11-026、F12-013。测试使用合成文件和回环拦截，不向真实运行环境写文件。

- 在保持目标、代次和原生会话 ID 不变时，先让 H086 返回新配置，再阻塞 H045。旧实现已丢弃输入，却仍留下可用控制。选文件发出一次 H101，模拟端返回 201，继续编辑的文字在目录更新后丢失。另一路让 H045 先更新，阻塞旧范围的 H086，再选文件。未登录的临时偏好下同样可复现。这里验证浏览器会发请求，未推断任何真实服务会接受。
- 在旧编辑器异步读取剪贴板或准备剪切后换账号或配置。即使新的草稿文字一致，旧事件也不能写入或截断当前草稿。H052 和 H080 同时 429 时，已保存草稿暂时不可见，空白编辑器不能覆盖它。单独的历史读取失败与初次等待控制另有正向对照。
- [工作台](../../rust-frontend/src/workspace/SessionWorkspace.vue)同时观察目录和控制版本。明确不符时撤销控制，暂停编辑，控制先变只触发一次目录复查。目录先变时已有刷新，无须重复读取。[失效处理](../../rust-frontend/src/workspace/runtime/workspaceInvalidation.ts)让组件换实例以废弃迟到的输入任务。[草稿](../../rust-frontend/src/features/composer/draftsStore.ts)分别处理隐藏的旧稿和真正的空稿，目录临时不可用时保留内容，暂停上传。普通初次读取允许录入，有效控制下的独立项目上传不依赖消息发送许可。
- [十一项测试](../../rust-frontend/tests/workspace/project-upload.mjs)在加入修复前的副本上三内核各 3/11，修复后三内核各 11/11。检查请求次数、旧文件选择、粘贴文字及文件、延迟剪切、同号跨目标、切换时的在途控制和恢复后的原稿。主工作树没有改动测试用的设备数据或业务身份。

### R17 P2 · 测量缺口与 R18 P3 · 键盘验证

- [时间线](../../rust-frontend/tests/timeline-performance.mjs)把 H052 活跃会话目录与 H080 一并计入发送期间的目录读取，原预算仍为 0。[稳定性测试](../../rust-frontend/tests/workspace-stability.mjs)增加独立扫描计数和不允许自动 POST 扫描的断言，原夹具将它从一般写操作中分出。[交互性能](../../rust-frontend/tests/interaction-performance.mjs)要求 Chromium 实际提供 CDP 布局数据，其他内核缺测时以 null 记录。
- 新增 [F24-137、155 构建测试](../../rust-frontend/tests/build-contracts.mjs)。通过实际配置的 Vue 插件回调核对不同组件同 ID 被拒绝。分别校验包声明、锁文件条目和已安装的 Vite、Terser 版本。原工作区安装版本 7.3.7 和 5.44.1 无法满足要求。私有副本用锁定的 7.3.8 和 5.51.4，四个旧检查与两个新增检查全部通过。未在原工作区重装依赖。
- [键盘验证](../../rust-frontend/tests/workspace/accessible-controls.mjs)的原脚本在 `da458a80` 与重构版三内核都复现同一超时。W18-565 至 567 的就绪审批已聚焦「同意本次」，第 129 行仍等摘要按钮持焦。保留原有展开、面板遮挡、返回焦点、草稿及零写入检查。新增就绪时校验同意按钮，实际按 Shift+Tab 回到摘要再展开。独立延迟待办详情，要求 Enter 后先聚焦摘要、完整展示才移到可用的同意按钮。两条路径均禁止响应写入。
- [原预期对照](../../scripts/frontend_acceptance/run_browser.py)通过 `--original-reviews` 关闭 [revisions.py](../../scripts/frontend_acceptance/revisions.py) 中的分支断言替代和上次阶段的新增展开步骤，同时保留技术性端口、渲染就绪和终态夹具。该模式不能混入条件探针或分支命中统计。Chromium 首次 8 文件 52/65，失败包括两项旧卡片焦点、通知、策略、两个保存焦点、目标读取提示、两个只读计划展开及四个连接相关断言。W19-700 的原定义明确保留旧读取错误，`24fdecdc` 的[分支修订](frontend-review.md)在复查成功后清除它。主线没有接受这项定义变动。验收时单列不同预期，不以分支修订授予原编号通过。

### FE11.6 阶段验证

使用锁定的独立依赖，入口 HTML 的 SHA-256 为 `0d3e3216a38b20883abd63ac15095147a7a186cd62b4629f8c2a4b0140d7686a`。业务代码相同，后续键盘和度量脚本在复制的同一构建上执行。阶段复验结果分开列示。

| 范围 | 结果 |
| --- | --- |
| 静态与工程 | 严格类型、Prettier、Ruff 836 文件、架构 11 项、412 个源文件、零适配层外直接 request 导入。身份预算仍为 16 处 18 次。全历史快照、逐号核对及验收工具 124 项通过。无需 Git 历史的 70 项另在无 Git 副本通过 |
| 单元与构建 | runtime 48、session-list 196、interactions 84、build-dependencies 6、domain 63、HTTP 15、assets 12、recovery 17、auth-coordinator 11、fixture-assets 3。生产构建、完整预算、固定身份夹具通过。工作台含间接加载与控制器 199,694 / 200,000 字节，正文存储压缩后 8,690 / 8,700 字节，非终端且不含任务的原始体积 1,449,447 / 1,449,521 字节。余量小，未扩大预算 |
| R10 专项 | 三内核各 7 文件 51/51，200 个实际断言位置。临时适配前的 6 个历史失败及后续局部补跑保留在各自的版本，未据此改写 FE10 统计 |
| 任务、菜单、审批、输入和上传 | 下方 10 文件共 235 题。Chromium 235 通过，Firefox 和 WebKit 各 234 通过，均跳过只用 Chromium CDP 从头像触发滚动及置顶排序的 1 题。Firefox 计划往返竞态单独连跑 12 次通过 |
| 无障碍及性能 | 三内核各 13 个 axe 场景，无自动报告的违规，每核 20 个场景与规则组合仍需人工判断。各 9 组补充控制检查、交互性能、20 秒单端重连冒烟通过。Chromium 时间线三轮堆检查和每视口 100 次普通发送通过。桌面和模拟手机绘制 P95 约 15.9 和 28.8 毫秒，额外正文及目录请求均为 0。每个视口另有 1 条刻意不确认的消息。性能结论按冻结候选和实际长稳另记 |

[双客户端稳定性脚本](../../rust-frontend/tests/workspace-dual-stability.mjs)用两个合成设备、独立草稿、同一模拟消息和待办状态，轮换前后台、断开与重连。H070 的待办键、代次、修订、按钮和红点均须吻合。三核各短跑 3 轮，实测 30.086、39.724、38.983 秒。额外扫描、丢失实时后缀、错误待办键的三个故障注入副本均被拒绝。仅检验脚本，未达到 2 小时。测量中一次正常操作若被错误记录为零请求，固定样本汇总现会拒绝，性能规则 8 项通过。

[逐核核验](../../scripts/frontend_acceptance/fe11_browser.py)先按 Git 提交和构建摘要复原脚本、端口及临时测试文件，核对完整 TAP 或脚本的完成标志，再校对断言表达式和命中计数。含跳过的批次、不同构建或内核、同一行含多个候选、仅执行操作的记录不能当独立通过。单核观察不能代表跨内核或服务验证。

以下命令从有依赖的独立副本根目录执行。原预期对照独立记录，遇到红项保留退出状态。完整历史核对需要分支的 Git 对象。

```bash
export PYTHONPATH=backend:tests:scripts
.venv/bin/python -B scripts/frontend_acceptance/fe11_snapshot.py --git
.venv/bin/python -B scripts/frontend_acceptance/fe11_current.py
.venv/bin/python -B scripts/frontend_acceptance/check_ledger.py --all
.venv/bin/python -B scripts/frontend_acceptance/review_ledger.py
.venv/bin/python -B -m unittest discover -s scripts/frontend_acceptance
.venv/bin/ruff check backend tests scripts
.venv/bin/ruff format --check backend tests scripts
for task in quality:types format:check quality:architecture test:matrix test:build-dependencies test:runtime test:session-list test:interactions test:auth-inventory test:domain test:http test:assets test:recovery test:auth-coordinator test:fixture-assets build; do
  npm --prefix frontend run "$task" || exit 1
done
npm --prefix frontend run quality:budget -- --full
npm --prefix frontend run test:auth-baseline
npm --prefix frontend run test:performance-limits
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  node --test --test-concurrency=2 frontend/tests/workspace/{drag-steps,session-actions,session-selection,plan-mode,task-progress,interaction-focus,project-upload,target-changes}.mjs frontend/tests/tasks/{modes,stages}.test.mjs
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --cases --conditions --jobs 1 --match catalog.test.mjs,proof-mid-editor.test.mjs,proof-mid-read-state.test.mjs,proof-early-batch.test.mjs
  npm --prefix frontend run test:accessibility
  npm --prefix frontend run test:interaction-performance
  RC_WORKSPACE_SOAK_SECONDS=20 npm --prefix frontend run test:workspace-stability
  RC_WORKSPACE_SOAK_SECONDS=30 npm --prefix frontend run test:workspace-dual-stability
done
PLAYWRIGHT_BROWSER=chromium RC_TIMELINE_HEAP=1 npm --prefix frontend run test:timeline
PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --original-reviews --match decisions-cards.test.mjs,proof-early-connections.test.mjs,connection-auth.test.mjs,paths-late-remark.test.mjs,settings.test.mjs,review-goal-transitions.test.mjs,probes-usage.test.mjs
```

## FE11.7 首轮回归后补修

首轮版本 `bef2b7d7` 的通过数、失败与跳过分开见[候选复验](frontend-fe11-candidate.md)。下表保留修复前的观察条件。源码位于 `frontend/src`，补测入口位于 `frontend/tests/workspace` 或 `scripts/frontend_acceptance`。测试中的权限、目标、用户、会话和文件均为合成数据。

| 编号与级别 | 触发条件及影响 | 改动与判据 |
| --- | --- | --- |
| R19 P1 · W20-029、W12-278 | R06 修复后若手机只配置次要字段，320 像素下权限等按钮可缩至 8 像素，重置文字越界 29 像素。三内核历史 `usage-status.test.mjs:54` 失败。无条件换行又会使迟到额度将状态栏从 28 撑至 54 像素、记录区从 521 压至 495 像素 | `features/models/StatusStrip.vue` 仅在两组同排待测时保留完整宽度，单组或展开后允许自然换行。复核 `session-preferences.mjs:373` 的 320、680、320 循环，四控件实际矩形、文字宽度、按钮可点且无写入。迟到额度仍查 28 和 521 两个高度 |
| R20 P1 · W18-276、286、584、942、943 | WebKit 首张审批卡在下一帧才从 (41,716) 移到 (611,661)，按标题可能命中工具栏。主线可复现。关闭后仍观察 6 个布局元素 | `features/interactions/useDockLayout.ts` 在浮窗节点就绪时定位，后续按帧合并。关闭或替换时清理元素集合、尺寸观察、输入事件、待执行帧及列表占位。与 `shared/browser/viewport.ts` 一起使用可取消的监听。用 `fe11_dock_anchor.mjs` 断言单卡、多卡、已有草稿下实际鼠标和模拟触摸命中、无审批提交、重复开关后资源释放 |
| R21 P0 · W17-086、122、123、125、160 | R04 覆盖了常规刷新。重试前 H086 返回连接代次不符、403、404 或 detached，随后控制读取长时间未回，原失败气泡、确认框、独立草稿附件仍可见。两种宽度下 8 个负例均可触发 | `application/commands/commandStore.ts` 在本次编辑器仍有效且未取得操作 ID 时先通知 `workspace/SessionWorkspace.vue` 暂停本地投影。忽略已取消和已切换编辑器的旧结果。用 `fe11_retry_preflight.mjs` 暂挂下一次读取，既检查内容已不可见，也检查没有第二次发送。两个同一授权且仅不可发送的对照仍保留草稿 |
| R22 P0 · W17-086、122、125、156 | H045 已移除该目标或不再允许管理，H086 和事件仍是旧的成功状态。阻塞后续 H045 后，可超过 8 秒保留旧行和本地内容 | `adapters/v2/commands.ts`、`domain/operation.ts` 显式区分撤权与离线，`SessionWorkspace.vue` 将已证实撤权交回既有目标清理入口。用 `delivery-boundaries.mjs` 单次撤权后持续挂起重查，验证立即清理、无重发以及重新授权不带回旧内容。临时离线单独验证 |
| R23 P1 · F18-113，W19-358、777、778 | 普通模式下 H096 返回前原生澄清已经结束，H086 只见前后两次空闲，输入版本和代理回复均已更新。未收到清单时仍等待 60 秒。早期修复又会打断已在途的 H088 并短暂误报，手动刷新恰逢超时也会重复读取 | `application/commands/usePlanRequest.ts` 仅在发送确认后判定，区分已观察到的活跃轮与两次空闲间的完整回复。缺少可核对的版本变化时继续等待。已有读取先完成，60 秒解除等待时复用在途读取。用 `plan_idle.mjs`、`plan_readback.mjs`、`plan_hints.mjs` 和隔离服务查请求数、事件顺序、提示、报告内容和按钮。超时只读，任何路径都不自动重发 |

### 失败用例与补测的关系

- MR06 原 `epoch` 用例把 H086 永久改到另一代次，仍期待旧失败气泡与独立草稿。与 W17-086 要求的输入范围核验冲突。首轮两种宽度乘三内核的 6 次失败保留。现在 `outgoing.mjs:383` 先拦截目录重读，验证确认框和旧内容消失、输入被禁用，再让 H086 实际核准旧绑定后执行原恢复断言。另增 `new-epoch` 确实切到新代次，必须经用户单击才能恢复独立文字，旧失败气泡不转移。两条路径均保留无重复写入的检查。
- W07-266、267 原 `drag-steps.mjs` 可能在菜单仍为空时取到初值。加入拖动前控件就绪、12 项完整顺序前置断言，保留逐帧移动、取消和停止后的顺序断言。
- R23 的普通新轮早结束可在 Python 服务与合成原生端重现。已见活跃轮但回执未到即结束的极端顺序由组件夹具注入，工作台发送期间会限制控制刷新，尚无证据证明该顺序在实际工作台发生。模拟时钟分别检查 59,999 和 60,000 毫秒，真实秒数另由服务配对记录。

## FE11.7 第二轮回归后补修

2026-12-29，复核 `34380fa0` 及主线 `da458a80`。下表使用分支和主线各自的冻结资源，隔离接口返回合成会话。下一版的[冻结记录](frontend-fe11-candidate.md#第二轮与复查)保留实际计数。

| 编号与级别 | 复现与影响 | 整改与验证 |
| --- | --- | --- |
| R24 P2 · W18-618、W12-243 | `decisions-cards.test.mjs:807` 三内核均报监听器残留。原观察器只记录显式移除，忽略浏览器收到取消信号时的注销。W12-243 同号第二个结果位置也未完整登记 | [观察器](../../scripts/frontend_acceptance/case_groups/interaction_layout.mjs)按目标、事件类型、回调和 capture 核对，取消信号和显式移除走各自的清理。保留挂载时 8 个监听及 1 个观察器、卸载后全零的断言，另实际派发 8 种注册组合。[独立对照](../../scripts/frontend_acceptance/fe11_listener_probe.mjs)证明取消和显式移除都零触发，capture 不匹配或未清理均能检出 8 次。W12-243 同时核对 `timeline_sync.mjs:21,61` |
| R25 P2 · W19-604、W08-111 至 113 及归档批量操作 | 目标视图未挂载时取用量返回空数组，归档选项尚未出现即查顺序。WebKit 首屏活跃列表已有内容，首次历史读取仍在途，注入 401 后被测页面可能在扫描前已正确卸载 | [隔离副本适配](../../scripts/frontend_acceptance/revisions.py)要求原行精确匹配，先等目标用量或选框，再执行原时钟、数值和选项顺序断言。扫描请求发出时再注入读取失效。保留显式点击、401、登录页、空目录、零写入。[首屏专项](../../scripts/frontend_acceptance/fe11_catalog_expiry.mjs)反向固定无扫描时的原竞态，核对同一次历史读取与卸载。未延长超时 |
| R26 P1 · W24-736 至 738、W21-006、008、169、W19-010 至 015、469、W07-169 | 阻断首个面板脚本。手机设置页留下两个 inert 区域，操作记录、子智能体与目标可导致桌面无可用控件且 Escape 无效。已预热菜单后直达计划会保留展开标识却无窗口。主线亦可复现。二次复核另见菜单编辑器等待时焦点退到页面正文 | [入口](../../rust-frontend/src/app/RcApp.vue)和[工作台](../../rust-frontend/src/workspace/SessionWorkspace.vue)复用加载与取消逻辑，管理、教程、设置、操作记录及任务分开跟踪。直达和预览仍并行请求菜单、任务，菜单缓存后仍独立处理任务加载失败。浮窗等待不阻塞聊天，迟到失败只恢复已丢失的焦点。[菜单](../../rust-frontend/src/workspace/SessionManagement.vue)编辑器未到时可取消。检查分包失败、迟到、撤权、恢复编辑、焦点和主动再开，禁止额外详情读取或业务写入 |
| R27 P2 · 构建体积与属性访问语义 | R26 的第一版在原 `nonTerminalWithoutTasksRaw` 上限外多出 261 字节 | [构建](../../rust-frontend/vite.config.ts)复用已有语法树变换，增补 scope、epoch、thread、signal、aborted、status、disabled、content、state 九个常用键。原频次阈值、预算、分组与加载策略不变。[测试](../../rust-frontend/tests/build-dependencies.mjs)比较压缩前后读取次数、取消、可选链和序列化字段，保持原用例 |

补修边界如下。

- R26 的等待与失败不执行任何工作区写操作。浏览器可能缓存失败的 ES 模块，界面给出刷新提示。未承诺在同一页面绕过浏览器的失败缓存。分包本身只缓存组件代码。
- [目录时钟](../../scripts/frontend_acceptance/fe11_directory_clock.mjs)独立控制未切换代次的目录变动，在 6 秒、靠近调度边界和有额外延迟时分别核验读次数、失效内容、确认框、草稿与零重发。历史 5 秒的超时保留。真实网络轮询不从组件时钟推算。
- [分页专项](../../scripts/frontend_acceptance/fe11_paging.py)区分 W08-058、067、121。单次 12 秒读取信号失效后需拒收晚到页、解锁并允许原游标重试。刷新打断时需按同一范围从首页恢复。主线和第二轮候选 Chromium 实测可先在约 9 至 10 秒中断，再用新的读取窗口，整次等待超过 21 秒。随后出现的 W08-026 设备历史目录暂不可用提示在刷新后清除。这里未将产品定义改成点击后累计 12 秒上限。

## FE11.7 第三轮回归后补修

以下复现来自 `fc3d9bd1`、再现问题的隔离中间构建或注明的主线对照。源码路径以 `frontend/src/` 为根。F/W 表示影响范围，单个用例不覆盖编号的全部条件。

| 编号、级别与范围 | 触发与影响 | 实施与验证 |
| --- | --- | --- |
| R28 P0 · W16-154、160、162、179、191、193、195、196 | 选择工程文件期间 H086 已返回新工作目录，同次 H045 或操作记录仍未到。沿用旧界面会把原件发往未复核的目录。账号或配置在同一代次替换时，上传中和完成后的旧文件名还会留在新上下文 | [上传控制](../../rust-frontend/src/features/composer/projectFileUpload.ts)对批次中每个文件等待控制核实，支持取消等待，再查选中会话、资格及原目的地。与 [工作台失效处理](../../rust-frontend/src/workspace/runtime/workspaceInvalidation.ts)一起清理选择、确认、进度、提示及错误。中间版本在核实第二个文件时丢掉第一个回执提示，已保留。检查 [控制屏障](../../scripts/frontend_acceptance/fe11_upload_barrier.mjs)、[绑定变化](../../scripts/frontend_acceptance/fe11_upload_reset.mjs)和[原工作台上传](../../rust-frontend/tests/workspace/project-upload.mjs)的请求数、目录、回执、取消和无残留 |
| R29 P2 · W08-011 | 主线和冻结版三内核都可把同一条活跃会话画两遍。原检查只覆盖集合大小和成员关系，重复行可以顶替另一条，重复 loadedIds 也能被去重掩盖 | [目录适配](../../rust-frontend/src/adapters/v2/catalog.ts)拒绝重复 ID，每条返回行必须消耗一个不同的活跃 ID。运行 [HTTP](../../rust-frontend/tests/http-transport.mjs) 与 [阻塞历史页](../../scripts/frontend_acceptance/fe11_active.mjs)测试，确认错误行从未提前展示且合法空页仍可用 |
| R30 P1 · W19-038 | 使外层页面可滚动，在计划正文滚至边界后继续使用滚轮。Firefox 可把外层从 240 滚至 0 或 880。独立 HTML 对照在 contain 和 none 也可穿透 | [浮窗](../../rust-frontend/src/features/tasks/PlanWindow.vue)仅在正文向外滚动且可取消时消费滚轮，保留正文正常滚动、缩放组合键和原生编辑控件。[视口专项](../../scripts/frontend_acceptance/fe11_plan_viewport.mjs)用实际滚轮检查正文和外层位置。[浏览器对照](../../scripts/frontend_acceptance/fe11_scroll_compare.mjs)单列，不用产品处理器改变其结果 |
| R31 P2 · W17-089、101、106 至 109、159 | 保留 16 条失败预览，依次收到 1,000 个新成功回声，可累积约 16,000 个无用历史键。直接清空集合又会使原 `delivery-state.test.mjs:131` 三内核失败 | [发送预览](../../rust-frontend/src/features/operations/outgoingMessages.ts)仅让能按文本核对的预览记录排除项。失败预览保留仍在窗口中的相邻位置，重试按当时的记录重新取样。[回声测试](../../rust-frontend/tests/interaction-preview.mjs)固定 16 条失败、128 条新回声及重试，另查带附件、无锚点、按 ID 精确匹配和顺序。仍需文本消歧的在途记录继续保留证据 |
| R32 P1 · F12-007、F23-035，W17-133、138 至 143 | 已核对仍未知的问号在后续 100 个回执挤出最近操作后仍可见，点击却不发送读取。[所属关系测试](../../rust-frontend/tests/commercial-ui/message-ownership.test.mjs)修复前 6/13 | [命令层](../../rust-frontend/src/application/commands/commandStore.ts)向预览所有者查询当前可见的原未知消息。读前、读后核实同一选择、身份、权限、操作、原对象和归属。已移出日志时只有明确确认或拒绝能更新该气泡。过期结果不得显示错误或建立新写入。回归 13/13 |
| R33 P3 · W08-119、120 | 两版的 503 续页失败在成功重试后仍显示旧错误。成功时、1.1 秒后、再扫描后同一提示数量为 1、1、0 | [目录协调](../../rust-frontend/src/features/catalog/useCatalogCoordinator.ts)按返回页面保存错误，成功替换后移除对应提示。另一目标的失败及 401、撤权分开处理。[重试专项](../../scripts/frontend_acceptance/fe11_paging_retry.mjs)要求三次均为零，核对游标和真实第三次读取，分开等待扫描完成和恢复续页深度 |
| R34 P1 · W09-060、W08-032、W10-088 | 同一连接代次换账号、更换配置或撤权，最后输入时间仍能进入替代会话的排序。确定删除后也可复用旧值。单清缓存会被仍在投影中的原字段再次写入 | [目录状态](../../rust-frontend/src/features/catalog/sessionCatalogStore.ts)同时清理缓存和绑定来源。拒绝或确认删除清除精确行，其他目标同号保留。临时掉线、普通归档和再次读取另测。[工作台清理](../../rust-frontend/tests/workspace-cleanup.mjs)原样加六个场景，修复前 49/54，修复后 54/54 |
| R35 P2 · FE0 至 FE10 架构门禁 | 原检查能查模块直接导入与类型环，经中间模块转发的跨层访问仍需人工追踪 | [传递依赖检查](../../scripts/frontend_acceptance/fe11_architecture.mjs)复用原约束，分析 TS、Vue 脚本、模板与动态导入，检查 412 个文件及 426 个间接依赖，另有 [8 个反例与正例](../../scripts/frontend_acceptance/test_fe11_architecture.mjs)。静态无环仍不能证明运行时职责完全独立 |
| R36 P1 · F10-015，W10-073、088、W09-060、W17-120 | R34 后，在确认删除或同代次换账号前截住 H080 首页或含重复 ID 的续页。放行旧响应会让已删除行短暂重现，或把旧输入时间写回。反过来，新目录先到、偏好后到时也可丢掉新时间 | [目录协调](../../rust-frontend/src/features/catalog/useCatalogCoordinator.ts)取消对应在途页、续页及排队请求，按变更目标在本轮认证读取中补读一次。已结束的批次由工作台调度复核。中间方案对未变化的目标多读一次，原 [目录时钟](../../scripts/frontend_acceptance/fe11_directory_clock.mjs)在三个内核均截获，已改为批内按目标复查。[时序专项](../../scripts/frontend_acceptance/fe11_catalog_race.mjs)拦截已生成的响应，用 DOM 变更记录捕捉中间帧，核实唯一删除请求、两种顺序、配置更新和另一目标。三内核各从 2/6 到 6/6。全部删除均为合成数据 |

### 约束与复查

R36 复核后的完整依赖树达到 200,050 字节，去掉跨模块订阅集合后仍达 200,027。构建中复用现有语法树变换的 `length`、`charCodeAt` 两个高频属性名，在 [依赖测试](../../rust-frontend/tests/build-dependencies.mjs)对照 Terser 压缩前后接收对象、getter 次数、可选链和中文及补充平面字符的 UTF-16 单元。未改预算、请求上限或旧题判分。单独检查无间接依赖的计数会少算 3,001 字节，验收必须使用 `quality:budget -- --full`。

[目录、撤权及资源专项审计](frontend-fe11-catalog-audit.md)保存修复前的 88 条独立样本。新验证不覆盖旧版本原始结论。

## FE11.7 第四轮补修

### R37 P0 待处理答案按账号及配置隔离

涉及 W18-407、424、736、742、743、780、783、825 和 W08-032。基线 `6939a5d4`，目标、连接代次、原始会话、请求键和题目保持相同。先输入合成自由文本，再单独更新原生账号偏好作用域或配置修订，随后核回新版问题。Chromium、Firefox、WebKit 的内嵌和浮窗均仍能看到「找回之前的答案」。原账号只变问题版本时确实应允许手工找回，两种呈现均能找回。测试没有提交答案。Python 常规换号会更新代次，这项测试隔离了代次尚未更新时的窗口，未证明线上存在跨账号写入。

[工作台清理](../../rust-frontend/src/workspace/runtime/workspaceInvalidation.ts)在放弃旧目标输入时一起撤销待办授权。清理在途索引及详情、旧回答、响应锁和待办视图，交给下一次完整目录核验恢复权限。[工作台装配](../../rust-frontend/src/workspace/SessionWorkspace.vue)保留同轮按目标重读，去掉重复的索引取消。未改动同账号短暂断线的保留规则或原生操作日志。

- [模块回归](../../rust-frontend/tests/interaction-state.mjs)和[工作台清理](../../rust-frontend/tests/workspace-cleanup.mjs)在旧实现 42/46，新实现 46/46。核对晚返、同号抢答、未知回执、同账号重连和另一目标的答案。原清理测试增加撤销索引事件断言。
- [浏览器复现](../../scripts/frontend_acceptance/fe11_answer_scope.mjs)旧构建每核 2/6，修复后每核 6/6。连同交互队列、问题编辑、生命周期、响应投递、目录时钟和目录竞态，每核 68/68。16 个前端工程入口及完整构建预算通过。HTML 摘要 `ed3fa37ad88b477fdaa1a3853ac287c45e69f4c8737f0ff66ec8fa8cb20a278d`，工作台全依赖 199,924 字节。

```bash
(cd frontend && node --test tests/{interaction-state,workspace-cleanup}.mjs)
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test --test-concurrency=2 scripts/frontend_acceptance/fe11_{answer_scope,directory_clock,catalog_race}.mjs frontend/tests/workspace/{interaction-queue,question-editor,pending-lifecycle,interaction-delivery}.mjs
done
```

### R38 P0 换绑后的历史目录与定位

- 涉及 F09-074、W08-015、019、030、032、067 至 070、119、W09-060、102、239。先主动读完续页，再只改变 H045 配置修订或 H073 账号作用域，保持目标、代次与原始会话编号，令 H080 首次回读返回 503。旧版可重新显示上个账号的历史行、已定位的行和原来的分页深度。核对失败提示时，相同名称的另一目标还可能被误清或错误保留。改变账号的合成场景只证明客户端边界，实际原生账号变更通常还会换代。
- [目录投影](../../rust-frontend/src/features/catalog/sessionCatalogStore.ts)清掉失效行上的终端和时间字段、定位行及目标的原始页面。同一目标先进入加载状态。[分页](../../rust-frontend/src/features/catalog/sessionPaginationStore.ts)区分目标换绑和单行删除，只有前者重置已确认的深度。[目录协调](../../rust-frontend/src/features/catalog/useCatalogCoordinator.ts)按目标记录每次回读的失败，不按名称消除告警。
- [历史页对照](../../scripts/frontend_acceptance/fe11_catalog_binding.mjs)在 `fbf6ce51` 三核各 1/3。新账号与新配置下的反例分别失败，未改变的对照保留原历史和已读深度。修复后只有明确点击才能读取新绑定的第二页。按旧页、加载入口、请求游标、新页、另一目标和写入次数逐个断言。
- [排序冲突对照](../../scripts/frontend_acceptance/fe11_order_recheck.mjs)在 `da458a80`、`68b918a5`、`6939a5d4` 三核各 2 例，共 18 个实例都在旧行退场处失败。H114 冲突后同时挂起两端 H073，先放行次目标，再释放首目标。仅首目标未换号才显示重新应用提示。暂停新 H052 时只允许未换号行可见，随后用不同的合成标题区分活跃和历史投影，最终核对原确认顺序、两端偏好及仅一次 H114。保留原 `review-order-transitions.test.mjs:175` 的失败。

### R39 P0 旧偏好、历史搜索和消息时间

W08-032、035、101、103、105 至 107 及 W09-035、039、042 至 044。拒权取消整轮刷新时，最后的偏好修剪可能永远不执行。重授的目标使用同一修订时仍能命中旧账号缓存。迟到的读取和保存还可能改变新快照。H090 排队及在途结果、H095 缓存和退避计时也可在同号复用时留下旧数据。

[目标运行时](../../rust-frontend/src/application/runtime/useEnvironmentRuntime.ts)退出旧配置或权限时立即作废对应[偏好](../../rust-frontend/src/features/catalog/preferencesStore.ts)，保留用于识别账号变化的当前 H073。[历史搜索](../../rust-frontend/src/features/catalog/sessionSearch.ts)每批按目标取消在途与尚未开始的读取，不让旧 401、403、404 影响重授目标或另一目标。[消息时间](../../rust-frontend/src/features/catalog/sessionMessageTimes.ts)一并撤销该目标的定时器、读取和缓存。[本地作用域键](../../rust-frontend/src/domain/scope.ts)统一解析目标字段，回归含引号与分隔符。

[目录模块测试](../../rust-frontend/tests/session-list-store.mjs)在独立补证时，旧偏好组 113/117、旧检索和时钟组 117/125。部分反例直接需要新增的撤销入口，缺少方法时报错，只能证明模块缺少这一生命周期，不能作为浏览器已泄漏数据的依据。另用 R38、R40 与 R44 验证真实页面的切换和写入结果。

### R40 P0 历史正文与实时订阅

针对 W08-032、W12-065、096、218、W14-011 至 017、W22-040。在同号换绑期间延迟原正文、首次订阅帧和执行记录。仅清空缓存仍可让已显示的正文及晚到的控制提示继续进入页面。旧版[读取器](../../rust-frontend/tests/conversation/reading.test.mjs)和[实时帧](../../rust-frontend/tests/conversation/streaming.test.mjs)的独立补测分别 10/16、9/13。

[正文读取器](../../rust-frontend/src/workspace/transcriptStore.ts)保留定位，撤掉页面、书签、活动读取及旧的输入验证。[工作台](../../rust-frontend/src/workspace/SessionWorkspace.vue)核对当前目标、行与偏好后才重新读取，不带回原账号的书签。未加载、归档和已加载会话分别覆盖。[实时订阅](../../rust-frontend/src/application/realtime/useTranscriptSubscription.ts)同步发空范围，监听重新选中的对象，防止同一更新周期换回原编号时漏订或承接上次序号。W14-011 仍按目标、代次和原始会话编号保留本页开关，执行明细必须由新订阅重新取得。取消同步注销的负控失败 4 项，移除选中对象监听失败 2 项。

### R41 P2 分包和状态重复计算

序列化状态和控制保护叠加后，两次完整工作台检查分别出现 200,167 和 200,035 字节，超过 200,000 的既有上限。[连接显示](../../rust-frontend/src/connectionHealth.ts)统一归纳正文状态。[菜单模块](../../rust-frontend/src/workspace/SessionManagement.vue)携带仅能从菜单进入的消息查找和[详情外层](../../rust-frontend/src/workspace/SessionDetailsDialog.vue)。详细数据的模块继续延迟加载，加载取消后不能开始读取。错误时提供明确提示，用户仍可决定是否导出已加载记录。

[桌面与触摸回归](../../scripts/frontend_acceptance/fe11_inspection_loading.mjs)覆盖 W12-001、014、040、057 至 063、279。核对首次菜单请求、查找输入焦点、取消和失败、前后焦点循环、拒绝下载、确认后文件名称及下载中实际包含的轮次，不导出未发草稿或其他会话。早期夹具误把其他会话才有的详情路径当作当前路径，成功分支 2 项超时。按现有适配器补齐该会话不带查询参数的 GET 夹具，保留原正文与读取次数断言。用户数据未进入测试。

### R42 P1 核对活动轮变化

涉及 W19-349、350 和 H086。先截住空闲轮的控制 GET，目录已进入活动轮并发布相同协作模式，随后放行旧 GET，延迟下一轮目录轮询。主线与第四候选在旧请求重叠时都仍显示整理阶段清单，未改为追加消息核对进度。没有悬挂旧请求的对照可按时更新。

[命令控制](../../rust-frontend/src/application/commands/commandStore.ts)让在途读取记住最后一次选中目录提示。只有起止或更换活动轮与结果不符时才发起新的权威读取，空闲用 null，未提供提示用 undefined。目录永远不能授权发送。覆盖活动轮开始、结束、替换、已一致、再次切换和旧提示不引发循环。[计划时序](../../scripts/frontend_acceptance/fe11_plan_refresh.mjs)同时检查原草稿、按钮标题、可用状态、行高亮、零写入。此证据只支持动作选择，实际发送及计划上报须另核对。

### R43 P1 账号入口与表单能力不一致

F02-003、F03-037、W02-019、W03-001 至 005、012 至 044、159、160、162、163。用账号票据、自助找回和公开注册三个开关的全部 8 种组合，核对点击、直接入口、离开、原口令字段与管理员入口。主线和此前重构版三核均在票据关闭且另外至少一个入口开启时出现每核 6 个错配，其中 4 次明确点提交仍提交旧登录表单。测试的 POST 全部拦截并返回 422。

[外壳](../../rust-frontend/src/app/RcApp.vue)按所选流程复查开关。[账号表单](../../rust-frontend/src/features/account/AccountTicketForm.vue)仅在票据开启时提供管理员恢复。邀请和管理员凭据仍需票据。公开注册按 F03-037 和当前可见入口处理。W03-001、012 至 020 的前置描述还包含票据开关，需主线统一。[能力测试](../../scripts/frontend_acceptance/fe11_registration_matrix.mjs)未证明后端放行注册。两个后端当前普通对照配置均开启票据，此为组合兼容性修复。

### R44 P0 撤销旧编辑授权和提交前检查

- W08-032、W16-154、162、180、W17-052、120、121、205、206、217、W20-197、W21-008。R40 保留的定位对象可能被当成仍可操作的会话。在 HTML SHA-256 `3a4443bc1f0d154117d05b75d2c44dbfccf81c32154c3f801781a8a3452dfb66` 的中间构建中，先在合成服务端完成 H086，延迟浏览器取得响应，再换号或改配置，截住新的 H052。行、正文与实时订阅已退场，放行旧 H086 后仍实际收到 H107 设置或 H093 中断。旧消息预览本身已阻止写入。初始 8 例三核各 1/8，未提交的配置弹窗本来就会关闭。
- [工作台](../../rust-frontend/src/workspace/SessionWorkspace.vue)区分目录定位和可编辑选择。重验期间后者为空，命令、编辑、附件、详情、设置、停止确认、搜索、历史和待办按同一选择退场。[命令模块](../../rust-frontend/src/application/commands/commandStore.ts)同步取消提交前读取，已发起的操作归原流水管理。普通旧 GET 即使完成也不能重新授权。预检失败后的通用提示只随同一行恢复，切换目标、代次或放弃恢复时清除。曾在 Firefox 复现该提示提前消失，模块反例为 0/3。随后新增放弃恢复一例，又检出 1 次旧提示残留。
- [14 个浏览器反例](../../scripts/frontend_acceptance/fe11_binding_commands.mjs)对账号、配置分别核对 7 种状态。按实际点击或按键捕获提交前请求，原生读取已完成才暂停响应。检查浏览器调用、网络请求、合成服务写入、已取消信号、新订阅和重授后输入。操作历史、停止确认、旧订阅更新和跨代次帧分别验证。早期夹具误拦普通后台 GET，或同时挂住旧 H080 令替换 H052 无法发出。改为分开控制确实已发出的请求，保留写入与界面断言。
- 配置修订包含[重命名环境](../../backend/codex_rc/server/connections.py)的 `config_revision` 递增。按现行 W08-032 边界，即使仅改名也会停止原输入并清理该配置下的未发送内容。若产品希望仅重命名可以跨修订保留，需要可核实的绑定连续性定义。没有以名称或同号推断可以继承。

## FE11.7 第五轮补修

### R45 P1 工作计划复位被在途手势覆盖

- W19-035，另查 W19-023、027、028。候选 `e6015c02` 和主线共享的拖动结束回调在丢失指针捕获时记住当前尺寸。按住左下角时按 Home 后移动并抬起，旧手势仍可重新缩放并写回。按住标题时也可移走已复位的窗口。同一轮事件里 Shift 加方向键后立即 Home，排队的尺寸写入还能重新创建 `rc.planSize`。
- [浮窗](../../rust-frontend/src/features/tasks/PlanWindow.vue)在复位或卸载时撤下移动、结束、原生拖动回调，释放该手势持有的指针。键盘操作等待 Vue 提交尺寸，复位前的更新不再落盘。正常移动、调整、记忆与复位均沿用原定义。
- [三个反例](../../rust-frontend/tests/tasks/stages.test.mjs)以同一组件环境复跑，Chromium、Firefox、WebKit 分别从 0/3 到 3/3。与原阶段和模式题合跑，每核 31/31。隔离构建 HTML SHA-256 `aca04f8a82bab3a1b9c7d638d424254c692d6e7c64ae7bd6bee2e8496fac2e5f`。类型、格式、架构、身份预算、矩阵和完整体积限制通过。

```bash
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine node --test frontend/tests/tasks/{stages,modes}.test.mjs
done
```

### R46 P1 从任务目标返回后丢失计划请求状态

- F12-021、F18-112/113，W19-055、356 至 358、777、778。普通模式请求更新，已收到消息回执但没有新清单时，打开任务目标再返回，仍在等待的更新和重新生成按钮已解锁，可能再次提交。讨论模式等待回复、发送拒绝提示和 60 秒重读也受影响。问题出在 [PlanActions](../../rust-frontend/src/features/tasks/PlanActions.vue) 随分区销毁，页面失去了请求的初始上报标识、轮次和计时器。
- [TaskProgress](../../rust-frontend/src/features/tasks/TaskProgress.vue) 在本次窗口生命周期持有[请求状态](../../rust-frontend/src/application/commands/usePlanRequest.ts)。目标分区不核对清单、不发起额外读取。返回后仍从原先的回执开始计时，若已超时则由返回本身触发读取。新轮次、撤接入、授权失效和关闭面板分别处理。发送取消不等于撤回后端已收到的消息，旧回执不会结束重新接入后的新发送。
- [工作台七例](../../scripts/frontend_acceptance/fe11_plan_return.mjs)在 `95b2ecf3` 每核均通过 2 项，另外 5 项失败。普通等待、目标页到期、拒绝原因、方案等待和 40 秒后返回均复现。测试使用浏览器时钟，检查请求分区、次数、确认回复、草稿及按钮状态。
- [父组件驱动的六例](../../scripts/frontend_acceptance/fe11_plan_unmount.mjs)另模拟直接改变分区。常规按钮和返回手势已限制发送中切换。第一版仅把回执移到父级，切页取消发送，回来后仍显示正在发送，前五例每核 2/5。将取消也归窗口持有后每核 5/5。第六例人为给目标载荷增加矛盾的计划字段，明确等到返回请求尚在途。此时仍显示错误分区提示，三核各 5/6。现由[读取模块](../../rust-frontend/src/application/queries/taskDetails.ts)在分区变化时统一撤下旧快照。末两种边界属受控组件输入，未在普通使用路径或 Python 真实响应上复现。
- 最终组件和工作台专项在 Chromium、Firefox、WebKit 每核 46/46，另有目标、重入和工具每核 28/28。HTML SHA-256 `8ced19b7f8ac15937a337010e2cc59a5851f28b363e416885e6e2131b84f880f`。类型、格式、架构、矩阵、身份预算、生产构建和完整体积预算均通过。含控制器的工作台传输体积 199,913 / 200,000 字节，余量有限。

```bash
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER=$engine
  node --test --test-concurrency=3 scripts/frontend_acceptance/fe11_plan_{return,refresh,unmount}.mjs frontend/tests/tasks/{modes,stages}.test.mjs
  node --test --test-concurrency=2 frontend/tests/tasks/{goal-reentry,goals,plan-tools}.test.mjs
done
```

## FE11.7 第六轮补修

### R47 P1 正文扫描身份过期后的信号清理

W09-039、040，H090。第五轮与第六轮三核均在历史第 630 题的 `aborted: true` 处失败。R39 的[搜索模块](../../rust-frontend/src/features/catalog/sessionSearch.ts)改用每目标的控制器。身份失效时已停止后续扫描并通知上层，但 finally 在组件释放前丢弃了这些控制器，前几个读取信号仍显示有效。未观察到越权读取或额外写入。

身份过期现在撤销整批信号后交给身份恢复。保留单一目标解绑只取消该目标，以及 403、404 处理失权行的逻辑。新增[双目标反例](../../rust-frontend/tests/session-list-store.mjs)在第六轮源码上两个信号均为 false，整套 218/219。修复后目录组 219/219，三个内核分别通过历史偏好 12/12 和工作台搜索与偏好 14/14。另通过类型、规范、架构、身份调用、矩阵和完整构建预算。HTML SHA-256 `58620132142244a45dd3fe2daddd75d6c1562206c1f1131b80c222d0a06402c6`。

```bash
npm --prefix frontend run test:session-list
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER=$engine
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --conditions --cases --jobs 1 --match preferences.test.mjs
  node --test frontend/tests/workspace/{catalog-search,session-preferences}.mjs
done
```

## FE11.8 联验补修

### R48 P1 首次打开提问时焦点丢失

`b0d28770` 的 [PendingCard](../../rust-frontend/src/features/interactions/PendingCard.vue) 用异步导入加载问题。原先的加载专项只检查了出现后的内容和撤回，未检查展开动作本身能否立即获得焦点。手机首次点击输入、摘要或查看时，[InteractionPanel.expand](../../rust-frontend/src/features/interactions/InteractionPanel.vue) 在 nextTick 之后查找焦点目标，此时只有加载提示。W18-288 至 290 失去焦点，历史 decisions-cards 还暴露草稿切回和过期读展示时序问题。与同意本次的审批聚焦是两条独立路径。

恢复静态导入，沿用既有审批和输入保护，避免迟到聚焦。保留第七候选的 [加载实验](../../scripts/frontend_acceptance/fe11_editor_loading.mjs)，仅在该提交复验延迟模块。新增[同步打开专项](../../scripts/frontend_acceptance/fe11_editor_sync.mjs)拦截任何独立问题模块请求，要求首次触摸即有焦点、选项完整、收起面板后保留草稿、Esc 隐藏本地卡片后请求仍待处理且无写入。最早的新增探针把 Esc 当成保留横幅的收起按钮，三核无法再次点击。按 [useDock.close](../../rust-frontend/src/features/interactions/useDock.ts) 分别操作收起和 Esc 后重新核对，原有测试保持不变。

为维持同步交互和原预算，构建期使用固定的 `@gfx/zopfli` 1.0.15 对不小于 128 KiB 的静态 JS/CSS 额外尝试三轮 gzip 压缩，验证解压后逐字节还原并保留短者。新增开发依赖不进入页面或服务运行时，代价为额外构建时间。工作台含控制器 193,805 / 200,000，非终端非任务原始体积 1,445,701 / 1,449,521，cleanDist 3,343,599 / 3,400,000。HTML SHA-256 为 `05d224d5da98c34713e43c52f9257ae0fe7b0e779a10e05a752d22ef74de17be`。16 个工程入口通过。三核分别重跑历史 decisions-cards 28/28、工作台 approval-panels、question-editor、mobile-interactions、interaction-focus 合计 55/55、同步打开 2/2。所有用例均为合成输入。

### R49 P1 手机浮窗遮住正文末尾的实时执行开关

F17-031、W14-004、008、W18-584 至 587、603 至 605。390 × 820 下先打开聊天，再收到可忽略的异步问题。历史 `review-workspace-click.test.mjs:114` 的直接点击在 `9b68fa97` 和 `0f7d36ab` 都会点到通知。实测开关纵坐标 582 至 618，卡片 556 至 617，聊天下沿 632，已滚到底。小幅下拉可让开关中心进入 15 像素间隙，但开关展开后又需重做。原主线 `da458a80` 与第六轮同位置可直接操作。保留第八轮失败。

[浮窗布局](../../rust-frontend/src/features/interactions/useDockLayout.ts)复用现有 ResizeObserver，清理时一起撤销高度。[移动布局](../../rust-frontend/src/workspace-ui.css)仅在手机聊天有折叠通知时为正文末尾增加卡片高度与上移量，保持原浮窗锚点、视口和输入区布局。初版 padding 能通过原九题，但未改变内容盒高度，既有 ResizeObserver 在不触摸时未重新贴底，故使用随内容一起测量的伪元素。不添加滚动监听器，不主动改写阅读位置。

- [触摸专项](../../scripts/frontend_acceptance/fe11_mobile_tail.mjs)先检查真实命中元素，随后点开、关闭，检查通知保留、未进入阅读模式、未派发四类写入，关闭后留白和动态属性均清除。390 × 820 和 390 × 560 的前两题在第八轮、首版补丁分别三核均 0/2。最终三核各 3/3，第三题核对向上翻阅旧消息时位置不动。另以三核原样运行历史模块，各 9/9，未放宽点击条件。
- 第九候选构建 HTML SHA-256 `7b5b89bb1d5a1963c131cb8c1391e6ef73fe59cc8fc3782bd44527fb2496c23e`。类型、格式、架构、领域、会话列表、认证、资源、依赖、模拟资源、HTTP、运行时、恢复、交互、性能限制与矩阵共 16 个入口通过。生产构建与完整预算通过，含控制器工作台 193871/200000，干净产物 3344031/3400000。按用户要求不运行长稳。

### R50 P1 审批详情收起后抢回空输入框焦点

W18-297，关联 W18-276 至 279、561 至 567。第八轮 B、D 的 panels-context 各 6/6 在 W18-308 后未通过 W18-297。在 `9a6b3eb9` 以 Python、双设备 Chromium 复现，31 个检查点后中止。详情摘要失焦、空编辑器获焦，面板按要求收起，但重建快捷按钮后焦点又移回「同意本次」。两帧后仍停在该按钮。卡片内容已撤下，未发生决定或消息写入。

- [InteractionPanel](../../rust-frontend/src/features/interactions/InteractionPanel.vue)现在监听前台审批是否具备同意条件，沿用上下文完整性、提交状态、响应禁用和选项校验。展开时取消原有焦点重试。收起同一详情不会触发新的首次聚焦。[快捷按钮](../../rust-frontend/src/features/interactions/approvals/QuickApproval.vue)共享禁用条件，发出响应前仍检查选项。
- [新增断言](../../scripts/frontend_acceptance/fe11_approval_input.mjs)在修复前的 Chromium 桌面和触摸均失败。修复后三核各 6/6，核对原审批首次获焦、草稿、组字、主动回空输入框、实际按 x、焦点次数及三类写入为零。连同焦点循环、首次答题与手机末端专项，三核各 14/14。原双设备 Python Chromium 复跑同一上下文题完成 83 个浏览器和 1 个原生检查点。
- 第十候选 HTML SHA-256 `13d356237ffb2f65fab5701f2a0a04ec22d7ca73cc1cf2cbe53ec8dec11c0c75`。与 R49 相同的 16 个入口、构建、完整预算通过，JS/CSS 共 1884007 字节，干净产物 3343959 字节。
