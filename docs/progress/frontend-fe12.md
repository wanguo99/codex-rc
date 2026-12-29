# FE12 功能补齐与统一构建验收

2026-12-29。起点 `0811b40d`，前端代码 `a739f687`，主线及清单 `9b68fa97`，最新 Rust 检出线索 `bc1da31e`。仅前端分支，使用隔离合成数据。沿用新版交互。取消长稳，不发布。

| 阶段 | 输出与验收 |
| --- | --- |
| FE12.1 | 复核静态与部分项，输出可重建的待查清单，优先修复实证功能缺口 |
| FE12.2 | 复现附件、待办、窗口及目录异常，核对最终界面、回执和写入次数 |
| FE12.3 | 拆分工作台独立职责，运行权限、卸载和分层检查 |
| FE12.4 | 固定 Rust 版本，逐项核对 14 个旧差距，分开记录局部与完整结果 |
| FE12.5 | 用固定工作量检查大目录、资源和体积，原预算不变 |
| FE12.6 | 统一产物执行工程、三核桌面与触屏和四组服务回归，记录失败、未测及合并判断 |

## FE12.1 证据复查与目录修复

[筛查工具](../../scripts/frontend_acceptance/fe12_triage.py)从固定 Git 对象提取 FE11 数据，检查当前产品清单、逐号判定、直接服务证据和后继。不根据静态映射授予新结论。根目录执行 `.venv/bin/python -B scripts/frontend_acceptance/fe12_triage.py --jsonl` 输出 2,808 行，或使用 `--id W09-251` 查单号。2,677 个部分项按下一步工作分为服务证据对照 1,997、共用断言拆分 558、其他浏览器补测 104、另有专项或冲突 18。另有 117 项静态、14 项 Rust 差距。该分组用于筛查，不能将证据不足当成功能缺失。

### R51 P1 切换排序没有撤销原手势

W09-251、122 至 125，F09-065。鼠标按住会话行，在越过拖动阈值前或出现浮层后用键盘切换排序，原行保留。旧版仅清空候选，移动时仍出现拖影、内联排序与占位，两个条件各测得 5 个残留节点，Chromium 0/2。[重排状态](../../rust-frontend/src/features/catalog/sessionReorderStore.ts)现在用单个惰性取消信号同步撤销同一列表内的等待、动画及预览，保留各行卸载和提示词的独立清理。[回归](../../rust-frontend/tests/workspace/drag-lifetime.mjs)在松开前检查零残留，松开后核对新排序不变、零移动写入。三核各 2/2。连同拖动步长和行选择，Chromium 26 项通过，Firefox、WebKit 各 25 项通过和 1 项原有跳过。

### R52 P1 目录续页回环与超时反馈

W08-058、059、064、069、070。A → B → A 回环若正好出现在要求的最后一页，旧刷新逻辑会先发布错误页，手动续页也只比较相邻游标。另一个反例中，读取达到 12 秒时错误被当成主动取消，页面没有提示。[合并逻辑](../../rust-frontend/src/domain/environment.ts)随当前目录快照记住已消费游标，刷新和手动继续共用发布前检查，末页释放。[分页状态](../../rust-frontend/src/features/catalog/sessionPaginationStore.ts)区分截止时间和主动取消，保持已读页，等待用户重试。这只覆盖 H080 相同公开游标，无法识别后端对相同原生位置生成的不同值。

- [目录测试](../../rust-frontend/tests/session-list-store.mjs)在原实现 230 通过、2 失败，修复后 232/232。覆盖主动取消无提示、失败不写入、显式重试、深度与既有行。第一次仅按标题过滤时 Vite 提前结束，改用完整套件取反例。
- 两项修复合并后，三核各跑 drag-lifetime、catalog-paging、catalog-availability、catalog-search，均 24/24。领域、类型、格式、架构、身份预算、生产构建和全量体积预算通过。命令在隔离锁文件安装副本执行，浏览器取生产 dist。

## FE12.2 上传隔离与联验可靠性

### R53 P0 文件选择结果进入另一个会话

W16-007、165。会话 A 打开文件选择器，切到 B 并打开同类选择器，随后向旧节点投递合成的 A 文件。旧产物的普通草稿收到错误文件，工程入口向 B 提交了 A 的文件，且真正的 B 选择不再生效。[选择器](../../rust-frontend/src/features/composer/useAttachments.ts)失效时更换两个输入节点，接收事件时同时核对当前节点。保留目录、权限和代次复核。没有向实际工程上传文件。

[新增回归](../../rust-frontend/tests/workspace/project-upload.mjs)分别核对草稿内容、工程请求和当前选择仍可用。原实现 Chromium 两例失败。修改后 project-upload、interaction-delivery 三核各 37/37。run_browser.py 重放 uploads-attachments、uploads-project、proof-mid-attachment-scope 各 25/25。原 fe11_mobile_preferences.mjs 三核各完成四组检查，未重现 Firefox 选择超时，不能由此断言旧超时根因。领域、架构、身份、格式、严格类型、生产构建和原预算通过。

### R54 P2 双设备与父窗口的验收时序

- W18-471。B 端确认后 A 端可能先收到请求列表再更新卡片。实际观察两者相差约 39ms。[探针](../../scripts/frontend_acceptance/async_question_label.mjs)在原定位器时限内等可见首卡的精确标题，仍检查列表、写次数和卡片。B 组 Chromium 两视口各完成 33 检查。
- W19-628。WebKit 下父目录一次性路由注销与操作记录请求重叠可导致同一请求被二次放行。用两个回环 GET 复现。[目录拦截](../../scripts/frontend_acceptance/plan_parent_catalog.mjs)只处理首个匹配请求，核对设备、目标、代次、原始行和交付，再放行后续读取。失败只报告步骤。B 组原产物 WebKit 桌面连续三次完成各 4 浏览器和 1 原生检查。[专项](../../scripts/frontend_acceptance/test_fe12_pair_waits.mjs)三核各 3/3，覆盖过期标题、交错请求及错误。保留 FE11 旧脚本指纹，旧证据在对应提交复核。
- W10-157、165、166。C 组 Firefox 桌面在 Rust `bc1da31e` 重跑 catalog-recovery-default 完成 8 检查，包括双项未知、刷新和未重发。未稳定复现旧超时，不以单次成功作根因判断。

## FE12.3 操作记录入口与回执

R55 P2，W21-008、045 至 049。工作台原来分三处决定进入历史的目标。命令入口直接使用 selected，其余先检查管理权，管理核对还有等待期间原窗口被替换的风险。[入口协调](../../rust-frontend/src/features/operations/operationPanel.ts)统一使用已核验选择和实时可管理目标。核对返回后重查原入口对象、待办和授权，卸载后拒绝继续打开。新建只传目标，管理只传原目标与会话。网络、服务回执、受限记录归属仍由 operationHistory 负责，面板保留目标切换与取消读取。

[状态测试](../../rust-frontend/tests/session-list-store.mjs)新增 5 例，含同编号跨目标、替换、已解决、撤权和卸载，总计 237/237。operation-history、operation-receipts、session-menu 三核各 32/32。领域、格式、身份预算、架构、严格类型、构建和体积预算通过。工作台仍是大型装配组件，本次仅拆分可以独立测试的入口职责。

## FE12.4 Rust 差异复核

先按开工时最新的 `bc1da31e` 复测主线与 FE11 产物的 [14 条差距](frontend-fe12-rust.md)，每组 16 个场景，保留原断言失败和额外正向检查。W19-105、517 的单项行为与原组合结论需要区分。未从普通回执猜测计划已确认，未删减 H016 完整写入字段。

运行中远端新增 `37dca744`、`0db8c514`，已单独冻结后者作为本轮最终后端。仅 Rust 实现的偏好、存储和初始化代码变化。C 组主线前端 333 个跟踪文件及 176 个 Rust 文件核对通过，实际嵌入资源清单 `d69bf4ab`，可执行文件 `459deccd`。新版四组重验及独立正向写入检查在 FE12.6 归档。旧版 422 仅用于对照。

## FE12.5 大目录重复渲染

R56 P2，W09-130、134。原来工作台每次更新都为每个关闭的[快捷菜单](../../rust-frontend/src/features/catalog/useSessionQuickActions.ts)生成新对象。现在只共享有限个不可变的按钮状态，每次仍检查当前权限、归档、可编辑和忙碌。无打开行时省去行标识计算。没有缓存任何会话、权限或回调。新增 2,000 行用例修改前 237 通过、1 失败，修改后 238/238。session-actions、drag-lifetime、drag-steps 三核各 26/26。

对照 `15928c4b`，用 Chromium 交替顺序三轮运行 `RC_CATALOG_SAMPLES=3 npm run test:catalog-pressure -- ../before`。每组 4 目标 × 500 行、36,146 个 DOM 节点，80 次矩形读取，零续页、排序、生命周期或命令写入。首 500 行中位 501 → 479 ms，全部行 2,287 → 1,959 ms，加载长任务 23 → 19。拖动帧 p95 为 27.7 → 28.8 ms，未测得拖动改善。未强制 GC 的堆数据不作泄漏判断。

原构建预算全部通过。工作台 178,885 / 190,000，含控制器 190,503 / 200,000。领域、严格类型、格式、架构和身份预算通过。固定次数切换和发送在最终产物阶段记录，没有运行长稳。

## FE12.6 首轮候选与补修

`8090faaf` 资源清单 `4e0e7849`。三核工作台九文件 Chromium、Firefox 各 93/93，WebKit 92/93。历史上传各 25/25。固定堆检查桌面和模拟手机各切换 60 次、发送 100 次，监听数增量均 0，堆增量分别 390,948 和 478,696 字节。原预算通过。四组首轮双设备均完成，不能替代下述独立反例。

- R57 P1。R51 已消除残留排序，但按住还没移动时，变更筛选、设备、排序或进入批量管理，浏览器仍能在松手时向原行投递点击。Chromium 原产物四例失败，批量管理下错误勾选一行。现在[取消手势](../../rust-frontend/src/shared/browser/rowDrag.ts)时也拦截尚未越过阈值的旧点击，保留键盘和下一次真实指针操作。独立[十例回归](../../scripts/frontend_acceptance/fe12_drag_scope.mjs)覆盖 W09-122 至 125、251 各两个时点，三核各 10/10。搜索样本中原行确已卸载，仅覆盖该分支。未真实执行批量操作。
- R58 P2。W16-154、162、180 WebKit 初跑等待 control 超时。预置目录二次刷新时，旧夹具拦截了 control 并等待放行，晚装的监听看不到该请求，后续刷新又复用了它。合成交错重现同类超时。将[请求监听](../../rust-frontend/tests/workspace/project-upload.mjs)前移到安装路由之前，保留 7 秒时限和所有结果断言。固定交错 2/2，常规两轮 4/4。首跑未记网络次序，无法断言唯一原因。

## FE12.6 最终前端候选

`2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659`，主线 `9b68fa97`，主线清单无差异。前端生产资源摘要 `287a39b13cf325a9ed674729b8fc8daadd496a880d141e7bce461e68ec2a409f`。B 和 D 均为 113 个原件、81 个 Brotli 和 81 个 gzip。A 和 C 使用主线的 `d69bf4ab`。脚本初始版本 `73d6111a` 的 backend 树与主线相同。所有服务均为隔离临时实例，使用合成 SSH 及原生目标。

### 代码与浏览器

- vue-tsc、无未使用项检查、格式、架构、身份、生产构建、资源和分包检查通过。415 个源文件，适配层外直接请求导入为零。身份预算 16 个位置 18 次引用。体积检查 46 项，工作台 178,898 / 190,000，含控制器 190,518 / 200,000，cleanDist 3,346,789 / 3,400,000。余量不大。
- 领域 64、会话状态 238、运行时 54、恢复 17、身份协调 11 均通过。构建依赖、夹具、交互、HTTP、性能限制、矩阵测试通过。Chromium 身份基准、交互延迟及性能、固定请求预算通过。无障碍首轮在空格确认后等待最后选项可见超时，原 8 秒限制下同一构建完整复跑通过。13 个页面扫描未报确定违规，仍有对比度、可访问名称等工具无法判定项。未证实首次超时的唯一原因。
- Chromium、Firefox、WebKit 各完成工作台 11 文件 114/114，历史上传 3 文件 25/25，另各完成严格拖动 10/10 及快捷菜单 2/2。R57 的[前版观测](frontend-fe12-drag-before.jsonl)三核各 6/10。R58 本轮未再超时。以上是所选用例，未重跑 FE11 全部历史场景。
- `RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 PLAYWRIGHT_BROWSER=chromium npm --prefix frontend run test:timeline` 的原始标准输出经 fe11_heap.mjs 核对。桌面、模拟手机各 60 次切换、100 次发送，三次采样监听数分别保持 313、293，堆增量 392,000、485,276 字节。绘制 p95 为 15.8、16.3 ms，回显 p95 为 57.3、59.4 ms。固定负载不是长稳。未访问真实设备、真实 Codex、用户数据或正式服务。

### 四组对照

[逐场摘要](frontend-fe12-pairs.jsonl)含每组 54 个运行结果。一次观察可以是预期拒绝，不能直接当作一条功能通过。9 项任务各跑三核和宽窄两视口。主矩阵冻结 Rust `0db8c514`。[新版 Rust 专项](frontend-fe12-rust-final.md)另列 38 次进程及原 14 项差距，不与主表相加。

| 组别 | 完整观察 | 失败 | 失败位置 |
| --- | ---: | ---: | --- |
| A 主线 / Python | 53 | 1 | WebKit 桌面上传收尾，页面报告 ResizeObserver 循环，未拦截越界请求 |
| B 重构 / Python | 54 | 0 | 所选场景完成 |
| C 主线 / Rust | 46 | 8 | 6 次偏好旧预期，2 次窄屏目录恢复 |
| D 重构 / Rust | 46 | 8 | 6 次偏好旧预期，2 次 Chromium 目录恢复 |

- 双设备同一会话、待办关闭、父会话、计划布局、新偏好保存与修订冲突均有四组各六场结果。W18-471 在双端远端切题后核对请求、剩余列表、首题标题和无普通消息。W19-517 单独检查本轮、仅历史、二者共存和 Plan 四种布局。确认重新生成后的替换仍属 W19-350。
- 旧偏好探针预期 Rust 拒绝写入，现会等待拒绝提示超时。保留 12 次失败。新 [H015/H016](../../scripts/frontend_acceptance/fe12_appearance_pair.py) 与[前端面板](../../scripts/frontend_acceptance/fe12_appearance_pair.mjs)同时检查真实保存、另一设备读回、非法值不落盘和冲突不重试。四组各 6 次，每次 10 项界面、7 项服务检查。主动读回与收到事件后自动刷新分开。
- R59 P2。W10-157、165、166。旧测试在确认前模拟后台，可能先触发前台身份及连接检查，页面拒绝写入，随后第 93 行等待请求失败事件超时。受控延迟复现零 POST。现在[仅拦截到符合条件的 POST 才模拟后台](../../scripts/frontend_acceptance/catalog_batch_recovery_pair.mjs)，重载期间仍模拟后台。保留原 4 次超时，另计四组共 24 次重放，全部核到 7 项界面和 1 项原生检查。旧报告没有触摸和调度时序，未断言每次失败原因相同。
- 第一候选 A/B 的 WebKit 桌面上传曾各报一次 resize，最终 B 通过，A 仍保留失败。当前没有足够证据定位具体观察器。未屏蔽页面错误。

### 复验入口

从候选源码做独立归档，使用对应锁文件依赖和生产 dist。使用归档的 Python 虚拟环境，设置 `PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance`。运行 run_browser.py 时每次指定 PLAYWRIGHT_BROWSER。工作台使用 `--suite workspace --jobs 3 --match drag-lifetime.mjs,catalog-paging.mjs,catalog-availability.mjs,catalog-search.mjs,project-upload.mjs,operation-history.mjs,operation-receipts.mjs,session-menu.mjs,interaction-delivery.mjs,session-actions.mjs,drag-steps.mjs`。历史使用 `--suite history --jobs 2 --match uploads-attachments.test.mjs,uploads-project.test.mjs,proof-mid-attachment-scope.test.mjs`。另用 node --test 运行 fe12_drag_scope.mjs 和 fe11_catalog_highlight.mjs。

四组旧基准使用 fe11_services.py 分开运行 clients、interaction-topics 与 preferences-appearance、补充集的 uploads 与 catalog-recovery 及 task_views-parent。每个名称以 --case 同时指定 -default 和 -narrow。原脚本来自 `73d6111a`。独立副本仅更新目录恢复脚本重跑 catalog-recovery 两视口。布局使用 fe12_rust/rows12.py 并复制同目录 fe12_rows_pair.mjs 至归档的 scripts/frontend_acceptance。新正向偏好用本次提交的 fe12_appearance_pair 两文件。均使用实际配对的 dist，Rust 附加 --rust-binary。按 engine-desktop.jsonl、engine-narrow.jsonl 保存独立报告，Rust 偏好文件名前缀为 rust-。用 [fe12_services.py](../../scripts/frontend_acceptance/fe12_services.py) 输入三份私有运行目录及 --settings、--layouts、--recovery 导出。任一失败保留失败状态和非零退出。原始日志留在私有区。

### 首次保存与双设备追加

冻结四组后，Rust 增至 `f5eb5706`，其中 `d52cc870` 修复首次保存偏好未通知其他设备。旧版无设置账号 W22-224 写端只提交一次且成功，另一端没有收到 E08，未发起 H015，顺序未变。有历史设置的账号可收到通知。新版本以相同前端重建两个二进制，三次顺序变化均自动读回，保留原订阅、计划及草稿。[补充版与旧版对照](frontend-fe12-notifications.md)仅覆盖所列增量，未用该后端重跑整组。

- 同一[双设备正向检查](../../scripts/frontend_acceptance/fe12_order_sync_pair.py)在 Python 主线和补充 Rust 上对两种前端各跑三核。[12 个组合](frontend-fe12-peers.jsonl)均完成 34 个检查。使用旧测试固定源的临时副本启用完整正向分支，未更改旧版拒绝预期。另以最终前端分别重放 interaction-delta 的 personal chat shortcuts、settings reset affects、layout events ignore、stage order keeps 四题，shared-preferences 两题及 plan-mode 的 personal chat controls hide independently 一题，三核各 7/7。核实待处理方案入口、菜单、手势、工作计划内可操作性、执行提示、模式和草稿。
- W24-789、790、792 原先由完整设置写入失败阻断。现在有双端实测及独立按钮检查。W24-098 仍缺两组非默认菜单顺序普通保存后在双后端保持原配置的完整对照，记部分。前序报告中各版本的失败保留。

### 清单、证据边界与合并意见

[功能候选位置](frontend-fe12-features.jsonl)按 `2a6e7260` 重算 1,442 F，覆盖 7,152 个生效 W 及 6 个替换号。[原静态项](frontend-fe12-static.jsonl)逐号保留源码、断言与观察条件，[复验方法](frontend-fe12-static.md)区分首次插桩问题和有效断言。首轮 85 条通过、32 条部分。叠加最终手势五条及 W24-788 后，原 117 条共 91 条通过、26 条部分。

[本轮 140 条判定](frontend-fe12-results.jsonl)中 102 条通过、29 条部分、9 条明确差距。原 2,677 条部分验证中，5 条升级为通过，另有 2 条追加证据仍部分。14 条明确差距中 4 条改为通过、1 条改为部分。其余条目沿用对应历史条件，不外推成末版实测。累计 **4,444 条已验证通过、2,699 条部分验证、0 条仅静态、9 条存在功能差距**。统计只针对交互。功能映射不等于运行通过。清单目录与主线无差异。

- 9 条仍受 Rust 能力限制。W11-044、W14-049 为原生多页回环在公开游标变化后未拦截。W19-105、108、349、350、356、358、778 涉及独立上报标识、同内容重报、异常清单、500 阶段、确认及提前解锁。首次自动读取与超时重读存在正例，完整路径仍受阻。保留服务侧责任，未添加猜测成功的兼容逻辑。
- 目前暂缓合并。需优先收齐跨端、共同断言及服务路径的结果，继续定位 WebKit resize 与键盘焦点超时。完整旧矩阵尚未在末版执行，当前样本通过不代替历史全量复跑。保留 FE0 至 FE11 和各轮原失败，不做长稳，不发布。

复核可在仓库根执行以下命令。fe11_snapshot、fe11_current 和 check_ledger 继续核历史视图。新的 fe12_verify 直接读完整账本，防止把历史视图当作当前统计。剥离本轮追加后严格比对 `0811b40d` 原字节，旧版重算仍为 4,344 / 2,677 / 117 / 14。

```bash
.venv/bin/python -B scripts/frontend_acceptance/fe12_progress.py
.venv/bin/python -B scripts/frontend_acceptance/fe12_verify.py
.venv/bin/python -B scripts/frontend_acceptance/fe11_snapshot.py --git
.venv/bin/python -B scripts/frontend_acceptance/fe11_current.py --require-delta
.venv/bin/python -B scripts/frontend_acceptance/check_ledger.py --all
.venv/bin/python -B scripts/frontend_acceptance/fe11_features.py --strict --mapping --commit 2a6e7260c2673fae8a4a9e525d32cc7ae3e1a659 | cmp - docs/progress/frontend-fe12-features.jsonl
```

### 收尾核对

验收工具单测 250/250，Ruff 检查和格式检查、文档链接、历史重建及清单一致性检查通过。核对远端时主线仍为 `9b68fa97`。Rust 后续到 `ad946f73`，相对补充版新增 `cffdbc99` 管理员更新控制及文档，未重跑该版本。主矩阵、首次保存补测与此后新增功能分别记账，不操作实际更新通道。
