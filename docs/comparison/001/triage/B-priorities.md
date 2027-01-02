# 001 · B 组历史输入的 78 条优先记录与 1 条补查

[优先表](web/priority-B.tsv) · [全量失败](web/failures.tsv) · [逐次明细](web/details.tsv) · [摘要](web/summary.json) · [A 归档](../../../acceptance/001/archive-A/jobs.jsonl) · [B 归档](../../../acceptance/001/archive-B/jobs.jsonl) · [复算方法](web.md)

**优先拆开 W21-007 的 6 条联合断言和 W23-014 的缺失回执。** 前者关系到换目标后是否显示上一个会话的内容，现有回执无法证明哪项条件失败。后者有一条两次均没有有效报告。另有 18 条涉及规范差异，3 条 H079 涉及历史计时标准。将它们合并为新版页面缺陷会误导修复。

## 核对范围

[001](../../../../integration/batches/001.json) 的 A、B 均使用主线 `315a1e8b` 的 Python 服务，分别加载原版与 `05ab68e4` 的新版 Web。每组首轮 2,556 个任务。A 首败 305 个，11 个复跑吻合，余 294。B 首败 157 个，18 个复跑吻合，余 139。其中 60 个 A、B 末次均未吻合，78 个 A 首次吻合，还有 1 个 A 复跑才吻合。本文逐一核查后两类，保留 79 个输入对应的 **158 次 B 失败**。这些是历史工作台任务，勿与[浏览器配对场景](../pairs/review/README.md)累加。

`P` 表示优先表物理行号，含表头。原表次序为 51 条多内核或复跑重现、1 条单次待核、8 条补证或核对记录、18 条核对要求差异。P39、P44 首次缺回执、复跑等待超时，靠其他内核的同表现进入第一类。P53 首次异常、复跑断言失败。另外 75 条优先记录的同表现次数均为 2，重复停在同一位置也可能有不同原因。附表的「补」只在全量失败第 442 行，不扩大原表。

下文旧脚本的文件名均相对 `05ab68e4:scripts/frontend_acceptance/`，行号按该对象。`registry_fixture.mjs:32–36,105–118` 在断言前更新标记，通过后才记录检查。异常只采集匹配栈的行号。`35` 多指公共断言，`login` 可能延续到后续页面操作，孤立数字不指明文件。以下按「前一检查 → 下一条件」核读，历史关联 [W](../interactions.tsv) 仅供定位。

后批路径以 [docs/acceptance](../../../acceptance/) 为基址，默认只报 B。006 的浏览器记录仅有 C、D，未用来推断 B。上游 `Ixxx` 与「前端验收」分别指 `661cc2c3:docs/progress/frontend-fe13-issues.jsonl` 的 `FE13-Ixxx` 和同目录 `frontend-fe13-acceptance.md`。只读核对已发布的索引、归档摘要与固定 Git 对象，未重跑历史输入。上游实测、模拟、其他批次和调整过准备条件的复查分开列示，均不冲销 001 的记录。

## 待办与计划

| P | 001 重复表现与脚本条件 | 后续证据 | 责任建议和复验条件 |
| --- | --- | --- | --- |
| 2、3、53 | `interaction_availability_pair.mjs:76–92`。隐藏页在 1,100 毫秒内应无读取。部分响应要核对首个修订与状态。P2 停在 84，P3、P53 停在 92，后两条表现不同。 | I072 对应启动请求可能混入修订推进后的读取。`c4c3d1c8` 调整请求匹配，前端验收 515–517 保留失败与 900 毫秒局部观察。`005/preference.jsonl:5–6,9–10` 各 2/2，`007/draft-and-access.jsonl:61–66,73–78` 各 6/6。第 57 行拒绝场景另计。 | 联调先核对请求对象和修订，前端检查 011 `64dd5213` 合帧后的隐藏、重新可见和取消。新条件下吻合不能解释三个旧输入的全部异常。 |
| 4–9 | `interaction_pending_pair.mjs:229–257` 已记录 FE7-pending-receipt。H092 等确认期间，Python 索引数量 1、无可答键且仍阻塞。六个组合均在 250 等第二端卡片移除，后面的索引检查尚未记成通过。 | I062 曾重现空标题或原卡。前端验收 450、461–462 记录 `d3fcc4a1`、`73e633b2` 各 6/6、每组 17 项。`002/pending.jsonl` 的 delivery 1/2、`002/delivery-retest.jsonl:4–6` 3/3、`003/pending.jsonl` 和 `004/catalog.jsonl` 的 delivery 各 2/2 属相关流程。 | 前端主查已交付键和计数，联调在通知完成前核对两端卡片、签名、可答键和原生次数。`010/completion-groups.md` 的完成后清卡、`011/pending.jsonl:55–66` 的关卡与排队都不能代替这一时点。 |
| 10–11 | `interaction_targets_pair.mjs:73–116` 已到 W18-792，Chromium 两视口均在 108 等两个目标的圆点，尚未到达 W18-793。另一个 Firefox 桌面输入 B 1148 → 2609 复跑吻合，未计入。 | I067、前端验收 454、464–466。`ec9055de` 启动 3/6，`ae513184` 限同代次最多多读一次 H052，隔离 Python 启动 6/6。三核各 4/4 是独立的时序模拟。 | 前端核查首次活跃页为空、历史页仍在途时双目标并发和圆点归属。补查不得跨代次创建会话行。 |
| 12–19 | `plan_return_pair.mjs:39–65` 在 FE8.H088.plan 之后停在 FE8.return.ready。首个 H052 是否完整并含目标、H080 的 30 条与游标、同范围计划状态和按钮可用性联合判断。尚未送出计划。即时及重试各四条，WebKit 对照均吻合。 | I071、前端验收 512–515。`c4c3d1c8` 的 `plan_return_pair.py` 预先核对活跃页。`005/return.jsonl:3–6`、`007/former-return.jsonl:9–12` 各 4/4，均为 Chromium。 | 验收脚本维护者区分未预读启动与已预读定位。分别记录首份目录、提交次数和返回路径，补 Firefox 两视口。不据此判定计划提交失败。 |

## 读取、回执和设置

| P | 001 可定位到的步骤 | 后续证据与下一步 |
| --- | --- | --- |
| 20 | `reader_budget_pair.mjs:35–38,78–98`。Chromium 桌面已到 FE5.slots.busy，即三次 H108 均真实返回 429 且提示等待一秒。W12-097.native 合并检查两次 1,000–1,149 毫秒等待、请求实际间隔、繁忙提示和手动入口。 | 联调先将计时器与这三次请求一一配对，排除页面其他计时器混入。前端再查实际重试数和手动入口。Firefox、WebKit 对照吻合，尚未定位到某个子条件。 |
| 21–26 | `receipt_publication_pair.mjs:448–477`。W17-077 已拒收六种不相符的 H068 终态。W21-007 同时检查 H086 受控 403 后的标记、按号拒绝后的待核对入口和草稿、切到同号另一目标后的错误提示、消息和编辑框。六组重复失败。 | **前端与联调优先拆分断言**，逐步核对原目标草稿、拒绝状态、换目标后各元素和写入次数。`007/priority.jsonl:181–186` 查并行收据，012 查目标预览。两者均未给出这里的逐条件结果，不能断定发生串稿。 |
| 27–32 | `settings_recovery_pair.mjs:119–150` 的 W20-206 已记录成功，核对过未决选择和两次操作。144 调用 `status_controls_pair.mjs:364–368`，在设置窗口消失后联合判断焦点回到模型入口且页面解除 inert。 | `011/navigation.json` 首轮第 13–18 项 settings-focus 6/6。新 `fe13_settings_focus_pair.mjs:120–200` 分开检查入口禁用、用户移动焦点、重开和恢复。前端与验收维护者核对旧条件下入口是否可获焦、页面是否仍不可用。无据判为保存失败。 |
| 33–34 | `status_scope_pair.mjs:101–122`。触摸下 Chromium 在 103 等待带 limited 的控制回包超时，Firefox 在 119 未满足放行前 demo 模型可见。两者只共享上次 FE8.status.scope 标记。 | `011/navigation.json` 首轮第 19–24 项 status 6/6。新 `fe13_status_pair.mjs` 分开观察目录、阻隔和放行，达到 W20-054、W20-001。联调与前端保留两条旧时序，核对首个控制请求归属和页面更新先后。 |

## 终端

- **P35，W23-008。** `terminal_asset_pair.mjs:142–149` 的 WebKit 触摸已看到加载失败和刷新提示，后续合并断言要求取消、恰好一次请求、未标无效且连接数不增加。I076、[008](../../../acceptance/008/menu-assets.json) 和 [009](../../../acceptance/009/menu-assets.json) 对照四个入口的分包加载。`bc0d0f8f` 与 `a0256061` 分别观察到重复请求与一次请求，属于另两版的浏览器夹具。前端构建负责人复验时分开记录预加载、动态载入、握手取消和终端打开次数。尚无依据把 001 归因于重复请求。
- **P36–46、P61，W23-015 账号与 W23-014 配置各六条。** 九条两次等待超时，P39、P44 先缺报告再超时，P61 Firefox 桌面两次缺报告。超时所附 `login`、`73` 无法定位登录失败。`terminal_binding_pair.mjs:73` 只在路由回调取请求，`registry_fixture.mjs:73` 也有公共调用。旧脚本 107–125 还等待旧连接和菜单摘要消失、手动关闭菜单、重新连接并检查新实例。联调先补报告和精确等待点，前端分步核对撤销、手动或自动关菜单、重新连接不复用旧实例。
- **绑定新版复查。** [008 终端复核](../../../acceptance/008/terminal-review.md) 的模拟范围不能充当绑定原脚本。011 的 `fe13_binding_pair.mjs:73–102,121–169` 使用更新的目录和菜单条件。[navigation.json](../../../acceptance/011/navigation.json) 的 `attempts[0]` 第 1–6 项账号 6/6，第 7–12 项配置 5/6。第 8 项 Chromium 触摸仍标 `login`、`73`，无已记检查。`attempts[1]` 第 1 项复验达到 W23-014。相同数字不足以断定同因，P61 也不得据此补成通过。
- **P47–52，菜单受限摘要。** `terminal_menu_pair.mjs:135–182` 在触摸已过 W23-364，桌面已过 W23-365、366。改为仅支持 Codex 的合成投影后，重新打开菜单在 172 等待原摘要超时，尚未核到 W23-369。I074 记录同一绑定撤回终端资格时摘要也被清掉。[008 原脚本](../../../acceptance/008/terminal-native.json) 的 `native-03` 菜单三核双视口 6/6 均达到 W23-369。前端继续核对仅保留同绑定的已确认文字、不建新连接，换账号、配置或代次时清除。此证据不覆盖 P36–46、P61，也不证明真实受限目标有可用槽位。

## 历史期望与当前要求

`pair_evidence.py:230–254` 按检查集合和重复次数比对。位置去掉行号，W22-149 将符合区间的实测撤销时刻归一，但保留两层计时和说明文字。不同历史记录只证明报告不等，公开摘要不含逐字段差异。

- **P54–56，H079。** `docs/progress/frontend-fe10-2.jsonl:1300` 的普通记录为调用方 12 秒、HTTP 单次 25 秒。A 2131–2133 普通入口吻合，B 同号及其复跑均不同。另一个严格入口 `FE_H079_STRICT_ATTEMPT=1` 在 `status_deadline_pair.mjs:98–137` 还要求两次 HTTP 单次计时均为 12 秒。A 2128–2130 及复跑 2823、2825、2824 未吻合，**B 2128–2130 三核首次吻合**。B 固定 `rust-frontend/src/adapters/http/client.ts:150–151,175` 对状态短读取 12 秒，与严格入口一致。主线与验收维护者应并列保留两套结果，分别核对按期撤销、重开在线和无写入。不能把普通历史差异报为 B 超时失效，也不能由摘要反推出全部差异字段。
- **P57–59，W19-469 面板。P60 与补，W19-471 应用。** 同一历史文件 1346、1348、1350、1352 的分包拦截次数随内核和视口有 1 次或 2 次。`task_assets_pair.mjs:21–51,78–89` 允许这两种计数并验证事件顺序，但仍把实际次数写进说明。I030 曾确认面板报告仅次数文字不同。本次四条优先记录及补查均为 `different-oracle`，没有能证明五条全都只差次数的明细。联调应分别核对网络事件、草稿、打开状态、预检和写入，保留原计数。008 和 009 的 `menu-assets.json` 中，TaskProgress 三核均为一次且通过，未列出 PlanRelease。不能用前者替代整个计划应用流程。
- **补查为何单列。** Firefox 触摸应用分包，A 2207 初次不同，2828 才吻合。B 2207、2692 均不同。同视口 Chromium 的 B 2206 → 2691 反而复跑吻合，A 2206 → 2826 仍不同。两组有不同方向的波动，不能由一次变化推断产品已修复。

## 需要共同确认的 18 条

| P | 冲突和已验证范围 | 责任建议与保留条件 |
| --- | --- | --- |
| 62–67 | `catalog_paging_pair.mjs:143–153` 的 W08-121 要求续页超时静默。I035 的 R52 显示提示。同批 `core.jsonl:30`、`mobile.jsonl:34`、`other.jsonl:133–136` 的提示路径 6/6，达到 W08-119、120。[001 静默复查](../../../acceptance/001/catalog-spec.jsonl) 第 4 行未过。`007/lifecycle.jsonl:181–192` 提示路径 6/6，静默路径 0/6。`009/adjacent.jsonl:31–36` 仅查提示路径 6/6。 | 主线与前端按 [INT-003](../../../issues/initial.tsv) 明确是否提示。保留旧行、游标、迟到页不追加、失败可重试和成功后清除提示均需单独核对。 |
| 68–73 | `delivery_preflight_pair.mjs:251–272` 的 W17-072 要求第三条失败消息立即可见。I039 说明脱离原生接入时 W17-086 暂隐本地内容。同批 `core.jsonl:28`、`mobile.jsonl:32`、`other.jsonl:125–128` 的 detached 6/6，采用带 FE13 前缀的新时序检查。`004/catalog.jsonl:23–24` 2/2，`007/priority.jsonl:163–168` 的 detached 6/6，核对脱离、同代恢复、重试和取消。 | 主线确认两个要求各自生效的时间点。前端在脱离期间和同代恢复后分开验收，保留原文本、失败入口、零误写与跨代次隔离要求。 |
| 74–79 | `goal_limits_pair.mjs:97–118` 修改浏览器所见整台目标的 `manageable`，在 116 仍等预览内的不可启动提示。`001/goals.jsonl:43–48`、`007/goal-edits.jsonl:43–48` 各 0/6。`001/goals-dismiss.jsonl:7–12` 的关闭路径 6/6。另见 `001/goals.jsonl:55–60` 的 proposal 6/6，W19-274 在 `goal_limits_pair.mjs:180–182` 检查仍有管理权但控制版本不可核对。[012 目标复核](../../../acceptance/012/scope-and-upload.md) B 24/24 验证两种 H045 投影、同号另一目标、重进预览或详情和原生次数。 | 主线与前端按 [撤权条件](goals/README.md) 区分 W19-022 撤出整个管理范围与 W19-274 只失去启动资格。另核 [INT-044](../../../issues/followup.tsv) 的原稿恢复。旧稿不再显示不证明永久删除，012 没改真实权限，不能据此关闭。 |

## 逐输入定位

下表均按源文件物理行定位。场景省略脚本名末尾 `_pair`、公共 Python 后缀与内核、视口开关。终端三类均为模拟输入。A、B 列指各自的 `jobs.jsonl`，箭头按该组实际先后排列。按完整任务名配对，P25、P26、P67 的 A、B 首轮行号不同。A 末次均吻合，B 两次均未吻合。全量列在 `failures.tsv` 可回查确切任务名、历史位置、关联 W 和其他内核。明细列按 B 两次失败各列一个 `details.tsv` 行号。末列保留筛查分类，两个不同分类按发生顺序写出。

| P | 场景 | 内核与视口 | A 行 | B 行 | 全量行 | 明细行 | B 筛查 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 2 | `interaction_availability hidden` | Chromium 桌面 | 883 | 883 → 2582 | 332 | 668 → 669 | 断言待查 |
| 3 | `interaction_availability partial` | Firefox 触摸 | 893 | 893 → 2584 | 334 | 671 → 672 | 执行异常 |
| 4 | `interaction_pending` | Chromium 触摸 | 1036 | 1036 → 2595 | 345 | 690 → 691 | 等待超时 |
| 5 | `interaction_pending` | Firefox 触摸 | 1037 | 1037 → 2596 | 346 | 692 → 693 | 等待超时 |
| 6 | `interaction_pending` | WebKit 触摸 | 1038 | 1038 → 2597 | 347 | 694 → 695 | 等待超时 |
| 7 | `interaction_pending` | Chromium 桌面 | 1039 | 1039 → 2598 | 348 | 696 → 697 | 等待超时 |
| 8 | `interaction_pending` | Firefox 桌面 | 1040 | 1040 → 2599 | 349 | 698 → 699 | 等待超时 |
| 9 | `interaction_pending` | WebKit 桌面 | 1041 | 1041 → 2600 | 350 | 700 → 701 | 等待超时 |
| 10 | `interaction_targets startup` | Chromium 触摸 | 1144 | 1144 → 2607 | 357 | 714 → 715 | 等待超时 |
| 11 | `interaction_targets startup` | Chromium 桌面 | 1147 | 1147 → 2608 | 358 | 716 → 717 | 等待超时 |
| 12 | `plan_return immediate` | Chromium 触摸 | 1360 | 1360 → 2640 | 390 | 779 → 780 | 检查断言 |
| 13 | `plan_return immediate` | Firefox 触摸 | 1361 | 1361 → 2641 | 391 | 781 → 782 | 检查断言 |
| 14 | `plan_return immediate` | Chromium 桌面 | 1363 | 1363 → 2642 | 392 | 783 → 784 | 检查断言 |
| 15 | `plan_return immediate` | Firefox 桌面 | 1364 | 1364 → 2643 | 393 | 785 → 786 | 检查断言 |
| 16 | `plan_return retry` | Chromium 触摸 | 1366 | 1366 → 2644 | 394 | 787 → 788 | 检查断言 |
| 17 | `plan_return retry` | Firefox 触摸 | 1367 | 1367 → 2645 | 395 | 789 → 790 | 检查断言 |
| 18 | `plan_return retry` | Chromium 桌面 | 1369 | 1369 → 2646 | 396 | 791 → 792 | 检查断言 |
| 19 | `plan_return retry` | Firefox 桌面 | 1370 | 1370 → 2647 | 397 | 793 → 794 | 检查断言 |
| 20 | `reader_budget` | Chromium 桌面 | 1597 | 1597 → 2667 | 417 | 832 → 833 | 检查断言 |
| 21 | `receipt_publication guard` | Chromium 触摸 | 1849 | 1849 → 2668 | 418 | 834 → 835 | 检查断言 |
| 22 | `receipt_publication guard` | Firefox 触摸 | 1850 | 1850 → 2669 | 419 | 836 → 837 | 检查断言 |
| 23 | `receipt_publication guard` | WebKit 触摸 | 1851 | 1851 → 2670 | 420 | 838 → 839 | 检查断言 |
| 24 | `receipt_publication guard` | Chromium 桌面 | 1852 | 1852 → 2671 | 421 | 840 → 841 | 检查断言 |
| 25 | `receipt_publication guard` | Firefox 桌面 | 1854 | 1853 → 2672 | 422 | 842 → 843 | 检查断言 |
| 26 | `receipt_publication guard` | WebKit 桌面 | 1853 | 1854 → 2673 | 423 | 844 → 845 | 检查断言 |
| 27 | `settings_recovery` | Chromium 触摸 | 2086 | 2086 → 2674 | 425 | 847 → 848 | 断言待查 |
| 28 | `settings_recovery` | Firefox 触摸 | 2087 | 2087 → 2676 | 426 | 849 → 850 | 断言待查 |
| 29 | `settings_recovery` | WebKit 触摸 | 2088 | 2088 → 2677 | 427 | 851 → 852 | 断言待查 |
| 30 | `settings_recovery` | Chromium 桌面 | 2089 | 2089 → 2678 | 428 | 853 → 854 | 断言待查 |
| 31 | `settings_recovery` | Firefox 桌面 | 2090 | 2090 → 2679 | 429 | 855 → 856 | 断言待查 |
| 32 | `settings_recovery` | WebKit 桌面 | 2091 | 2091 → 2680 | 430 | 857 → 858 | 断言待查 |
| 33 | `status_scope` | Chromium 触摸 | 2164 | 2164 → 2683 | 434 | 865 → 866 | 等待超时 |
| 34 | `status_scope` | Firefox 触摸 | 2165 | 2165 → 2685 | 435 | 867 → 868 | 断言待查 |
| 35 | `terminal_asset failed` | WebKit 触摸 | 2244 | 2244 → 2694 | 444 | 882 → 883 | 检查断言 |
| 36 | `terminal_binding account` | Chromium 桌面 | 2254 | 2254 → 2695 | 445 | 884 → 885 | 等待超时 |
| 37 | `terminal_binding account` | Firefox 桌面 | 2255 | 2255 → 2696 | 446 | 886 → 887 | 等待超时 |
| 38 | `terminal_binding account` | WebKit 桌面 | 2256 | 2256 → 2697 | 447 | 888 → 889 | 等待超时 |
| 39 | `terminal_binding config` | Chromium 桌面 | 2257 | 2257 → 2698 | 448 | 890 → 891 | 证据不足 → 等待超时 |
| 40 | `terminal_binding config` | WebKit 桌面 | 2259 | 2259 → 2700 | 450 | 894 → 895 | 等待超时 |
| 41 | `terminal_binding account` | Chromium 触摸 | 2260 | 2260 → 2701 | 451 | 896 → 897 | 等待超时 |
| 42 | `terminal_binding account` | Firefox 触摸 | 2261 | 2261 → 2702 | 452 | 898 → 899 | 等待超时 |
| 43 | `terminal_binding account` | WebKit 触摸 | 2262 | 2262 → 2703 | 453 | 900 → 901 | 等待超时 |
| 44 | `terminal_binding config` | Chromium 触摸 | 2263 | 2263 → 2704 | 454 | 902 → 903 | 证据不足 → 等待超时 |
| 45 | `terminal_binding config` | Firefox 触摸 | 2264 | 2264 → 2705 | 455 | 904 → 905 | 等待超时 |
| 46 | `terminal_binding config` | WebKit 触摸 | 2265 | 2265 → 2706 | 456 | 906 → 907 | 等待超时 |
| 47 | `terminal_menu` | Chromium 触摸 | 2347 | 2347 → 2707 | 457 | 908 → 909 | 等待超时 |
| 48 | `terminal_menu` | Firefox 触摸 | 2348 | 2348 → 2708 | 458 | 910 → 911 | 等待超时 |
| 49 | `terminal_menu` | WebKit 触摸 | 2349 | 2349 → 2709 | 459 | 912 → 913 | 等待超时 |
| 50 | `terminal_menu` | Chromium 桌面 | 2350 | 2350 → 2710 | 460 | 914 → 915 | 等待超时 |
| 51 | `terminal_menu` | Firefox 桌面 | 2351 | 2351 → 2711 | 461 | 916 → 917 | 等待超时 |
| 52 | `terminal_menu` | WebKit 桌面 | 2352 | 2352 → 2712 | 462 | 918 → 919 | 等待超时 |
| 53 | `interaction_availability partial` | Chromium 桌面 | 895 | 895 → 2585 | 335 | 673 → 674 | 执行异常 → 断言待查 |
| 54 | `status_deadline` | Chromium 桌面 | 2131 | 2131 → 2681 | 431 | 859 → 860 | 历史记录差异 |
| 55 | `status_deadline` | Firefox 桌面 | 2132 | 2132 → 2682 | 432 | 861 → 862 | 历史记录差异 |
| 56 | `status_deadline` | WebKit 桌面 | 2133 | 2133 → 2684 | 433 | 863 → 864 | 历史记录差异 |
| 57 | `task_assets panel` | Firefox 触摸 | 2201 | 2201 → 2688 | 438 | 871 → 872 | 历史记录差异 |
| 58 | `task_assets panel` | Chromium 桌面 | 2203 | 2203 → 2689 | 439 | 873 → 874 | 历史记录差异 |
| 59 | `task_assets panel` | Firefox 桌面 | 2204 | 2204 → 2690 | 440 | 875 → 876 | 历史记录差异 |
| 60 | `task_assets release` | Firefox 桌面 | 2210 | 2210 → 2693 | 443 | 880 → 881 | 历史记录差异 |
| 61 | `terminal_binding config` | Firefox 桌面 | 2258 | 2258 → 2699 | 449 | 892 → 893 | 证据不足 |
| 62 | `catalog_paging` | Chromium 触摸 | 136 | 136 → 2559 | 307 | 625 → 626 | 分页提示差异 |
| 63 | `catalog_paging` | Firefox 触摸 | 137 | 137 → 2560 | 308 | 627 → 628 | 分页提示差异 |
| 64 | `catalog_paging` | WebKit 触摸 | 138 | 138 → 2561 | 309 | 629 → 630 | 分页提示差异 |
| 65 | `catalog_paging` | Chromium 桌面 | 139 | 139 → 2562 | 310 | 631 → 632 | 分页提示差异 |
| 66 | `catalog_paging` | Firefox 桌面 | 140 | 140 → 2563 | 311 | 633 → 634 | 分页提示差异 |
| 67 | `catalog_paging` | WebKit 桌面 | 142 | 141 → 2564 | 312 | 635 → 636 | 分页提示差异 |
| 68 | `delivery_preflight controlled` | Chromium 触摸 | 319 | 319 → 2565 | 315 | 639 → 640 | 脱离显示时序 |
| 69 | `delivery_preflight controlled` | Firefox 触摸 | 320 | 320 → 2566 | 316 | 641 → 642 | 脱离显示时序 |
| 70 | `delivery_preflight controlled` | WebKit 触摸 | 321 | 321 → 2567 | 317 | 643 → 644 | 脱离显示时序 |
| 71 | `delivery_preflight controlled` | Chromium 桌面 | 322 | 322 → 2568 | 318 | 645 → 646 | 脱离显示时序 |
| 72 | `delivery_preflight controlled` | Firefox 桌面 | 323 | 323 → 2569 | 319 | 647 → 648 | 脱离显示时序 |
| 73 | `delivery_preflight controlled` | WebKit 桌面 | 324 | 324 → 2570 | 320 | 649 → 650 | 脱离显示时序 |
| 74 | `goal_limits permission` | Chromium 触摸 | 592 | 592 → 2571 | 321 | 651 → 652 | 撤权范围差异 |
| 75 | `goal_limits permission` | Firefox 触摸 | 593 | 593 → 2572 | 322 | 653 → 654 | 撤权范围差异 |
| 76 | `goal_limits permission` | WebKit 触摸 | 594 | 594 → 2573 | 323 | 655 → 656 | 撤权范围差异 |
| 77 | `goal_limits permission` | Chromium 桌面 | 595 | 595 → 2574 | 324 | 657 → 658 | 撤权范围差异 |
| 78 | `goal_limits permission` | Firefox 桌面 | 596 | 596 → 2575 | 325 | 659 → 660 | 撤权范围差异 |
| 79 | `goal_limits permission` | WebKit 桌面 | 597 | 597 → 2576 | 326 | 661 → 662 | 撤权范围差异 |
| 补 | `task_assets release` | Firefox 触摸 | 2207 → 2828 | 2207 → 2692 | 442 | 878 → 879 | 历史记录差异 |
