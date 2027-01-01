# FE11.2 合并前独立复审

2026-12-28，审查对象为 [FE11.1 固定的 Git 对象](frontend-fe11.md)。前端基线 `68b918a5`，最后产品代码 `60692e61`，产品清单 `96bfb982`。本报告先于本轮获取主线和正式合并。下文的路径、行号、测试失败和建议均针对该基线。修复和新组合的结论另记，保留这份报告供反查。

**判断为部分达到原设计目标，暂不具备合回主线的条件。** 已经形成有实效的协议适配、会话运行时和功能模块。FE0–FE10 的编号分工及若干专项结果可以重建。撤权时的在途读写、拖动跨登录残留仍可复现，末版也未通过全部旧断言。累计通过数无法代表同一版前端及两版后端的通过数。

## 逐阶段对照

按 [原计划](frontend-matrix.md)、[分层设计](frontend-architecture.md)、第一父链、被测源码与各阶段逐号证据交叉核验。数字为主责 W 的历史末次记录，顺序是通过、部分、差距。代表提交用以定位实现，分阶段中间版本及后续更正均保留。

| 阶段及代表提交 | 实现和能够复核的交付 | 限制或反例 | 历史记录 |
| --- | --- | --- | --- |
| FE0 `bfc1b09c` 起 | 起点与清单基准的前端同树。分工、250 项重点集、308 项原部分验证及 [双客户端](frontend-dual-client.md) 可追查 | 首版含控制器 203,227 B 超出后续 200,000 B 门槛。原目录的撤权问题也能在起点重现 | 7,152 项分配 |
| FE1 `b7d3255a` 至 `ab1c2c44` | 启动壳、身份协调、设备绑定、HTTP 与实时订阅分开，登录未拉入整个工作台 | 登出边界还须处理组件树外的拖动副本 R03 | 210 / 93 / 7 |
| FE2 `2139a8b4` 至 `f1361fed` | 导航、通知、偏好适配和设置分离，失败不显示保存成功 | H016 要看另一端事件和重开回读。菜单滚动断言欠精确 R09 | 623 / 485 / 115 |
| FE3 `bbaca3c4` 至 `d6c65b9c` | 账户表单、连接代次与凭据编辑寿命有独立逻辑 | 编辑器与连接状态有类型环 R07。连接拒绝仍可能触发阅读位置写入 R01 | 299 / 209 / 82 |
| FE4 `6d94577b` 至 `56bed485` | 已加载、历史分页、投影、筛选排序及批量生命周期分离 | 拒绝前发起的旧分页结果能重新投影 R02。历史 Rust 的排序拒绝不能计业务成功 | 577 / 108 / 151 |
| FE5 `93c76950` 至 `22ff3e3a` | 时间线读取、渲染、锚点和执行记录独立，切换与长消息有浏览器观测 | 正常切换的保存流程不适用于撤权 R01。阅读状态的旧夹具失效 R10 | 529 / 68 / 57 |
| FE6 `e8869f17` 至 `2a522b0d` | 编辑、附件预览、输入法、命令回执与草稿各有作用域及测试 | 提示词拖动和控制权丢失后本地气泡有残留 R03、R04 | 757 / 95 / 20 |
| FE7 `1a9fcf35` 至 `54c3c44f` | 待处理索引、详情、请求版本及回答生命周期独立于已读 | FE10.7 保留红点时扩大到未核实索引 R05。撤权后旧目录竞态见 R02 | 818 / 44 / 92 |
| FE8 `d6f5d096` 至 `ba30d811` | 计划与排序、目标、模型和额度分开，目标草稿按会话保留 | 额度迟到修复与原逐帧约束冲突 R06。主体工作台仍决定很多刷新顺序 | 719 / 31 / 287 |
| FE9 `9e6211a0` 至 `a081244e` | 独立终端适配、开关、握手、挂载和释放已分离 | 合成 PTY 的成功以及关闭时的拒绝分别有用。真实机器和后端实现另核。R08 有错误源码路径 | 260 / 5 / 411 |
| FE10 `f2b528fe` 至 `68b918a5` | 同号回执、草稿复查、加载预算和服务配对有真实增量。清理旧直连和桥接，新增拒绝回收 | 多轮配对分散在不同提交。旧测试另有红项，长稳未跑满，详见下文 | 4,792 / 1,138 / 1,222 |

### 结构与工程边界

- 对比 `git diff -M --stat bfc1b09c..68b918a5 -- frontend/src`，406 个变更条目，增加 23,122 行、减少 15,916 行。按本地脚本模块和 Vue 单文件统计，203 到 410 个文件，排除生成声明的代码约 39,323 到 46,525 行。用 Vue 编译器和 TypeScript AST 区分运行时和纯类型引用，运行时边从 436 增到 749，前后均未发现运行时环。适配器外直接导入请求的文件从 13 降至 0。按模块边界分工有实质进展，文件数量本身不能说明耦合程度。
- `frontend/src/workspace/SessionWorkspace.vue` 约 3,700 到 2,575 行。运行时依赖 74 到 55，顶层函数 93 到 28，watch 20 到 10，顶层变量绑定约 358 到 400。setup 仍约 1,470 行，有多处通过稍后求值的回调引用后初始化的对象。身份、目录、已选会话、草稿和待处理失效的串联仍需要协同维护。另有 `transcriptStore.ts` 858 行、`TerminalPane.vue` 785 行、`RcApp.vue` 631 行。优先按失效规则和资源所有权减少交叉引用，避免用外置脚本或同义转发隐藏复杂度。
- 原架构检查和无未用符号检查能排除一类直接依赖和死代码，不能证明没有重复流程。R01、R02、R04 正是不同拒绝路径采用不同收尾步骤的反例。类型依赖仍有两组环。历史归档中的旧入口只服务重放，不能当成运行时兼容层加回。
- 核对 `.github/workflows/ci.yml` 及容器入口。日常前端分支推送不能推断主线和 PR 的 CI 通过，CI 也未替代全部历史断言、跨内核观察或长稳。版本敏感的证据工具应在具有相应对象的环境运行。

## 全量反查及证据边界

[复核程序](../../scripts/frontend_acceptance/fe11_baseline.py)固定读取 Git 对象，[实现定位](../../scripts/frontend_acceptance/fe11_locations.py)把独立 F 和生效 W 对到被审树，另有[负例及一致性测试](../../scripts/frontend_acceptance/test_fe11_baseline.py)。需要完整历史，包括清单指定的 Rust 历史测试对象 `76d85e70`，仅前端祖先的浅副本可能缺对象。命令在包含本报告的前端分支根目录执行。

```bash
python3 -B scripts/frontend_acceptance/fe11_baseline.py
python3 -B scripts/frontend_acceptance/fe11_baseline.py --jsonl | wc -l
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest discover -s scripts/frontend_acceptance -p 'test_fe11_baseline.py'
```

- 8,600 行含 1,442 F 和 7,158 W。942 F 有生效 W，500 F 单独维护。1,094 F 有前端引用，其中 928 有 W、166 无 W。另有 14 F 虽无直接前端引用仍有关联 W，剩余 334 F 两者均无。独立的 166 项逐项给出入口，含前后端共有 159 项和仅前端 7 项。静态入口只表明存在可检查的实现。
- 7,152 个生效 W 展开为 8,388 条 W→F 关系。6 个旧号转到 9 个生效后继。W19-346 → 772、773、774，521 → 517、785，523 → 522，525 → 524，528 → 527，530 → 529，均为 W19。旧号不重复计数。定义、实现和验收锚点按各自版本核查 62,846 次，FE1–9 主责套件核查 102,841 次引用。位置在界内只说明能定位，测试质量另查。
- 前端 13,644 次历史更新的末条分布于 **20 个前端提交**。4,792 / 1,138 / 1,222 可以复算。原 308 项部分验证后来分别为 221 / 17 / 70。末条恰在 `60692e61` 的只有 53 个 W，其中 37 个历史通过。按末条到基线对照，701 项至少有一处路径迁移，10 项列出的路径全迁移。3,324 项文件移动或内容有变化，其中 2,267 项原判通过。文件变动用来筛选复验范围，不能单独证明行为退化。
- 仅统计 FE10.2、10.3、10.7 同号服务观测，**包括明确拒绝**。两端有记录 1,887，仅 Python 1,801，仅 Rust 9，这三批均无同号记录 3,455。4,792 个历史通过中分别为 1,523、609、7、2,653。其他阶段可能有不同种类的证据。985 次更新涉及多构建，共 700 个 W。7 次标出提交缺该端同号观察，W01-003、W01-004、W04-022、W24-097、W24-723、W24-724 缺 Rust，W10-107 缺 Python。
- 历史 1,222 个差距按既有 Rust 归因脚本拆为直接 147、拒绝 3、前置 301、受阻 13、关联 758。须逐端重查当前能力，不应将一处入口缺失造成的多条关联计成独立产品缺陷。见 [FE10 原记录](frontend-fe10.md)及原始分批文件。

## 问题、反例和整改次序

编号为相关产品行为和受影响范围。引入时点以能重现的最早抽查版本为限。以下实验全部使用隔离合成数据。对被拒写入仅确认浏览器尝试，未观察到越权写入成功。

| 编号与范围 | 复现、影响与位置 | 建议及回归条件 |
| --- | --- | --- |
| **R01 P0** W08-033 至 035、W12-228，F09-085、F21-045、F15-069、F16-037 | 打开阅读同步，手动滚动后在一秒防抖内使 H052 返回 403/404。旧会话仍发 H103 PATCH。另测 H070 和 H045 成员消失。三内核复现，起点也可复现。`workspace/runtime/workspaceInvalidation.ts:97` 清目标调用普通 reset，`workspace/transcriptStore.ts:323` 的 revoke 才丢弃待保存位置 | 将撤权、离线待核和正常切换区别处理。取消撤权对象所有延迟保存及重试，断言没有多余写入，同时保留正常切换保存 |
| **R02 P0** W18-712、W18-652、W12-199，F15-047、F15-069、F16-061 | 延迟已发出的 H080，H091 拒绝后会话消失，阻塞拒绝后的新读，再放行先前 H080。被拒行重新可见，提示被旧结果冲掉。三内核及起点复现。`workspaceInvalidation.ts:111-127`、`features/catalog/useCatalogCoordinator.ts:194,231,264`。原 interaction-denial 只阻塞后发的刷新 | 撤销早于拒绝的投影提交资格，保留异目标同号会话。覆盖分页、后续重核和延迟返回 |
| **R03 P0** W15-186、W09-121、W09-123、W02-037，F21-037、F21-030、F09-065、F02-036 | 鼠标持续按下移动超过拖动阈值，提示词用 Esc 关闭，再经键盘登出和登录另一合成账户，释放前 body 仍有含旧文本的拖动预览。起点和末版均在 Firefox 复现行与提示词，Chromium 在关闭提示词弹层时短暂残留。`features/composer/PromptPicker.vue:137,176`、`SessionRow.vue:100`、`shared/browser/rowDrag.ts:54-60,109,182` | 在关闭、卸载、重新绑定和指针取消时同步移除预览、监听器及帧，不提交排序。保留正常拖放 |
| **R04 P1** W17-086、125，F12-032 | H086 返回 403/404 或 attached 为假后输入被禁用，先前本地失败气泡仍展示。起点可复现。`SessionWorkspace.vue:620-640` 的 forget 未同步更新 `transcriptStore.ts:316` 的输入核验，`features/operations/outgoingMessages.ts:60-87` 沿用旧值 | 撤销该对象输入核验和旧投影。分开处理短暂失败，验证另一个目标及可恢复草稿 |
| **R05 P1** W18-660、795，F15-003、F15-001 | 直接提供从未核实的非完整索引，行红点改变。三内核旧断言失败。`features/interactions/useSessionInteractions.ts:82-104` 在 `60692e61` 放宽检查。正常服务路径有 `application/interactions/pendingIndex.ts` 前置过滤，反例来自组件边界 | 仅保留同代次已核实索引在断线或重读失败时的红点，禁止据此回答。原始不完整索引无权添加或消除红点。并跑两组相反约束 |
| **R06 P1** W20-015 至 020、W12-278，F21-056、F16-024 | `adaa07e7` 在 `features/models/StatusStrip.vue:55,157` 同步执行变更测量，与帧内排程重叠。归档 paths-mid-geometry 的逐帧条件失败 | 统一按帧测量并用布局约束消除过渡换行。合并前临时副本的原几何测试和窄屏迟到额度配对在三内核均通过 |
| **R07 P2** 跨模块，含 W17、W20、连接管理 | `domain/operation.ts:32` 与 `domain/usage.ts:127`，`features/connections/useConnectionStatus.ts:3,7` 与 `useCredentialEditor.ts:4` 构成类型环。运行时环检查未覆盖。工作台大量回调隐含初始化顺序 | 统一共享类型的所有者，增补类型环反例。把失效和重读的时序放在可直接测试的协调层 |
| **R08 P2** W24-205 / F22-059，W15-191、W03-078、107 及上列跨构建记录 | `e61c8426` 写入不存在的 `workspace/TerminalPane.vue`，实际为 `features/terminal/TerminalPane.vue:614`，按文件名回退掩盖错误。将 V6679 的第 80 行改为 999999999 或交换 account_pair 的第 27、39 行，旧检查仍可通过。`check_ledger.py:160-165`、`review_pairs.py:41-49`、`review_ledger.py` | 追查记录版本和原路径，错误保留明确勘误。静态编号对应断言，动态编号对应实际运行记录。逐构建、浏览器及服务分开 |
| **R09 P2** W07-266、267，W15-178、179、191，F21-076、F21-037、F21-036 | 临时副本改变菜单滚动步长、提示词步长或移除观察器释放，旧测试仍绿。仅触发拖动或看滚动方向覆盖不足 | 对阈值两侧逐帧断言 8 像素、提示词边缘 24 像素内每事件 14 像素、落点、滚动保持和释放。新实验对照能识别变异 |
| **R10 P2** W08-029、042，F09-015、019、011，W12、W15 等历史清理 | `case_groups/catalog_scan.mjs` 在目录初始读取结束前划分计数窗口，偶发前置 GET。另有 proof-early-batch、proof-mid-editor、proof-mid-read-state 的工作台旧注入未提供必要端口，执行到 undefined.bind | 用明确就绪状态划分时间窗口，保留精确请求序列。只在隔离重放副本补全夹具，不改变历史产品实现和预期 |

## 本轮合并前重新执行

按锁文件独立安装。起点与末版 HTML SHA-256 分别为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`、`040fd8ec4264f1d436403ace821e583f8f951659c473e8dac7b2ce6f764e56d0`。下列命令在导出的 `68b918a5` 副本内执行，使用独立虚拟环境、Playwright 及合成夹具。历史用例按文件和断言定位，序号仅对应本次批次。

```bash
export PYTHONPATH=backend:tests:scripts
for task in quality:types quality:architecture format:check test:auth-inventory test:domain test:runtime test:session-list test:auth-coordinator test:http test:assets test:interactions test:performance-limits test:build-dependencies test:fixture-assets; do
  npm --prefix frontend run "$task"
done
npm --prefix frontend run build
npm --prefix frontend run quality:budget -- --full
.venv/bin/python -B scripts/probe-browser-receipts.py -v
for engine in chromium firefox webkit; do
  for task in test:baseline-ui test:review test:workspace-boundaries test:delta test:accessibility; do
    PLAYWRIGHT_BROWSER=$engine npm --prefix frontend run "$task"
  done
done
PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite workspace --conditions --jobs 3
PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --cases --conditions --jobs 3
for task in test:auth-baseline test:interaction-performance test:interaction-latency test:catalog-pressure; do
  PLAYWRIGHT_BROWSER=chromium npm --prefix frontend run "$task"
done
PLAYWRIGHT_BROWSER=chromium RC_TIMELINE_HEAP=1 npm --prefix frontend run test:timeline
```

1. 双客户端先验。模拟共享后台、审批重放、完成同步、响应竞争和订阅隔离 6/6，回环 Python 服务两份浏览器上下文的回执专项 6/6。用 FE10 的 Rust 对象 `eb5f1a54` 另建旧版程序，Chromium 单目标、双目标实际 H114 各五次返回 405，H016 返回 422，重新读取修订仍为 0，无另一端成功事件。拒绝保护成立，排序和偏好保存未成功。当前 Rust 将在四组合联验重新取证。
2. 规范和构建通过。架构 10，身份预算 16 处 18 次，领域 63、运行时 46、列表 159、身份协调 11、HTTP 15、资源 12、交互 81、性能门槛 7、构建依赖和夹具资源各 3 项。FE11 独立清单单测 7 项在本报告代码上通过。末版引导 4,955 B，登录 89,802 / 90,000 B，完整工作台 184,804 / 190,000 B，含控制器 196,447 / 200,000 B，净产物 3,354,949 / 3,400,000 B。输入状态块只余 7 B，正文读取压缩余 18 B。计划控件原始 10,795 / 11,000 B，任务进度原始 39,566 / 41,500 B。新功能须在原限制内复查。
3. Chromium、Firefox、WebKit 各 20 幅固定样本，页面横向溢出均为零。抽看 390×844 深色、844×300 无覆盖、761×840 分栏，窄列状态文字会截断，重点操作保留。各内核 review 34、delta 16、工作台边界、键盘与焦点检查通过，axe 各 13 次无自动违规，仍有颜色、可见文字与名称、跳过导航等待判定项。模拟触控、无屏幕阅读器，未替代真机和人工无障碍检查。
4. Chromium 工作台 616/616。**历史 1,450/1,456**。第 70 项 catalog 观察到额外一次额度读取，原样拆开重跑 18 次未再出现，WebKit 专项还观察到扫描前额外 GET。第 182 项 decisions-store 及第 566 项 paths-mid-geometry 见 R05、R06。第 740、848、867 项分别在 proof-early-batch:420、proof-mid-editor:165、proof-mid-read-state:5 的夹具中止，见 R10。失败批次不用于授予全量通过。
5. Chromium 身份基准 15 个样本启动身份查询各 1，业务没有额外身份读取。交互浮窗打开 76 ms，帧 P95 17 ms，确认场景点击到关闭 10 ms，拒绝和未知恢复断言通过。桌面和模拟移动各切换 60 次，峰值一条连接，监听器采样各稳定在 321、301。各发送 100 次，绘制 P95 16.6、17.4 ms，回显 P95 69.6、70.5 ms，阅读漂移 0.375 px，无缺失和重复。切换三次堆采样首末约 7.74→8.14 MB 和 7.70→8.22 MB。
6. 4×500 个合成会话，首 500 行 358 ms，全量 2,171 ms，DOM 36,144，加载长任务 23 次，拖动长任务 0 次，帧间隔 P95 22.7 ms。未强制 GC 的单样本堆差 21,795,260 B。大量节点和载入长任务值得继续剖析，不能由本样本判定内存泄漏。
7. Chromium 桌面短检 60.067 秒，6 轮重连。稳定性脚本硬检查周期定时器余额，DOM、监听器和堆仍须看采样及长期趋势。[原 FE10.7](frontend-fe10.md) 的 Python ASGI `1c86af28` 实际 36,646.008 / 43,200 秒，SIGINT、退出 130、complete=false。历次 OBS-03、H055 限流早停不能折算为通过。已用 `68b918a5` 隔离副本另起 43,200 秒 ASGI，5 个用户、10 个目标、10 个合成客户端、1,000 条元数据，180 秒故障周期。此处未计为通过，完成状态随 FE11.9 记录。各次运行独立计时，未覆盖正式发行的 24 / 72 小时。

**合并前登记 10 组问题，P0、P1 各 3 组，P2 共 4 组。** 尚无证据要求更改产品定义。大目录性能、自动扫描待判定项、原后端缺口及真实设备验证单列观察，后续对照结果决定处置。正式同步保留主线产品定义，优先复核上述失败，再以同一候选构建重新判断。
