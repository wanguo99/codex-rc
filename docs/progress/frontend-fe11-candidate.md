# FE11.7 候选构建和三内核回归

## 复验条件

前端分支以 `bef2b7d7913379ee7d0a400e61ab2a435845f763` 作为第一轮，清单为 `da458a80`。私有目录使用同一锁文件独立安装，Node 22.23.5，Python 3.13.5。在构建后的实际静态资源上运行 Chromium、Firefox、WebKit。执行器固定源码、构建、测试和输出摘要。工作台接口由浏览器夹具提供，设备为桌面和模拟移动端。服务配对、真实设备和真实 Codex 业务证据另计。

## 首轮完整结果

首轮 HTML 的 SHA-256 为 `0d3e3216a38b20883abd63ac15095147a7a186cd62b4629f8c2a4b0140d7686a`。下表按题名计数。失败保留其首个停止位置，停止后的断言不能由这个运行证明。跳过不进通过数。

| 套件 | 内核 | 通过 | 失败 | 跳过 | 共计 |
| --- | --- | ---: | ---: | ---: | ---: |
| 历史 | Chromium | 1,449 | 7 | 0 | 1,456 |
| 历史 | Firefox | 1,449 | 7 | 0 | 1,456 |
| 历史 | WebKit | 1,444 | 11 | 1 | 1,456 |
| 工作台 | Chromium | 679 | 3 | 0 | 682 |
| 工作台 | Firefox | 675 | 4 | 3 | 682 |
| 工作台 | WebKit | 677 | 2 | 3 | 682 |
| 合计 | 全部 | 6,373 | 34 | 7 | 6,414 |

### 34 个失败的处理

1. 三内核各 4 个 W19 历史题停止于 Shift+方向键旧位移、Plan 模式仍查找生成计划、浮窗无障碍说明未包含调整尺寸、讨论轮活动时的旧提示。分别见 `paths-mid-remark.test.mjs:287`、`planning-mode.test.mjs:231`、`planning-panels.test.mjs:43`、`refresh-plan-switch.test.mjs:134`。4 题合计关联 62 个 W，不能按题名连带给出结论。仅 W19-491、495、499、503 仍与主线新定义存在文字冲突，按[主线差异](frontend-fe11.md#需由主线处理的清单冲突)保留。
2. 三内核各 2 个快速面板历史题在 `proof-early-organization.test.mjs:201` 进入旧的无高亮断言。W08-130、132 明确要求唯一当前会话及持续高亮。保留旧失败，用 `fe11_catalog_highlight.mjs` 独立查底色、左侧标识、菜单、当前会话状态和目标。
3. 三内核各 1 个 W20-029 窄屏失败和 WebKit 1 个 W18-942 标题点击失败，见 [R19 和 R20](frontend-fe11-repairs.md#fe117-首轮回归后补修)。
4. WebKit 的 `delivery-scope.test.mjs:45,61` 共 2 项。第二项完成清理浏览器数据的原断言后，在补充身份条件中超时。串行三次各 5/6，失败位置分别为 H073、等待重试确认关闭、H045 后等待标题。夹具修改 HTTP 状态后仍发送原连接集合，普通目录事件的调度间隔至少 6 秒，原等待仅 5 秒。保留时间限制和失败结果。单独用 `rejected_binding.mjs` 验证账户、配置、权限、清除及断线，用 R21 和 R22 排除后一次请求掩盖问题。
5. WebKit 手机设置 `system-appearance.test.mjs:40` 进入 W24-031 通知时停止 1 次，W24-032 尚未到达。Firefox 的 W18-565 至 567 等待首张加载卡 1 次超时，原题独立三次，主动移焦和不移焦共 6/6。隔离复测未稳定重现两处超时，不能据此认定首轮已通过。
6. MR06 两种宽度在三内核各失败，共 6 次。W07-266、267 菜单就绪前取初值，在 Chromium、Firefox 各失败 1 次。见[恢复与隔离断言](frontend-fe11-repairs.md#失败用例与补测的关系)。

### 7 个跳过的处理

Firefox、WebKit 各 2 个通知窗口复用场景及各 1 个依赖 Chromium CDP 的触摸场景。WebKit 另有 1 个原生无样式文本框不支持手动调高的场景。保留父运行及其跳过原因。在相同浏览器下按文件再跑，`fe11_supported.py` 核对完整有序题名、数量和跳过原因，再独立执行可运行部分。工作台各 23/23、历史 17/17。未把跳过的能力改成已验证。

## 候选冻结前的检查

- [整改表](frontend-fe11-repairs.md#fe117-首轮回归后补修)记录了补修 R19 至 R23。控制层对照中，以相同 13 个场景比较普通模式澄清结束，首轮各 9/13，第一次调整后各 11/13，等待读取完成后各 13/13。进一步补足确认前的活跃轮、失败、超时、卸载和模式变化，三内核各 22/22。
- 无缓存生产构建 HTML 的 SHA-256 为 `63faad561c2ce70899d0c8d450067936e7067f82c5f32c1511c6612f670ac4f7`。完整预算通过。`composerStatusRaw` 7,993/8,000 字节、`transcriptStore` 8,690/8,700 字节、`nonTerminalWithoutTasksRaw` 1,449,450/1,449,521 字节，留量很小，保留全部原限制。
- 类型与未使用符号检查、格式、架构、依赖锁定、身份预算、领域、目录、交互、身份协调、资源、HTTP、恢复、运行时及性能限制共 16 个 npm 入口通过。架构扫描 412 文件，适配器外直接导入请求数 0。身份预算 16 个位置 18 个引用。矩阵 33 项与 FE11 专项 45 项通过。完整前端验收工具单测 132 项通过，包含上述工具单测。工具校验了可执行断言位置和结果边界，无法据此自动判定对应功能。
- 本页复验入口末尾的专项组合在三个内核各 112/112，无跳过。每个内核在锁定构建上用 Python 与合成原生端各执行新轮和活跃轮一次。6 次均实际到达业务结果。与组件时钟夹具分开。

### 复验入口

在隔离的相应提交副本中构建。脚本使用该目录下的 `frontend/dist`，结果记入私有 `.local`。完整套件中预期不符或跳过的题名须保留，三个内核分别查看退出码及 TAP 汇总。额外场景单独执行。

```bash
export PYTHONPATH=backend:tests:scripts
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend run quality:budget -- --full
for job in quality:types format:check quality:architecture test:matrix test:build-dependencies test:domain test:session-list test:interactions test:auth-coordinator test:auth-inventory test:assets test:fixture-assets test:http test:recovery test:runtime test:performance-limits; do
  npm --prefix frontend run "$job"
done
.venv/bin/python -B -m unittest discover -s scripts/frontend_acceptance
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --cases --conditions --jobs 2
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite workspace --conditions --jobs 2
  node --test --test-concurrency=3 scripts/frontend_acceptance/{fe11_dock_anchor,fe11_catalog_highlight,rejected_binding,plan_contracts}.mjs scripts/frontend_acceptance/{fe11_retry_preflight,plan_hints,plan_readback}.mjs scripts/frontend_acceptance/plan_idle.mjs frontend/tests/workspace/{delivery-boundaries,operation-receipts,drag-steps,session-preferences}.mjs
done
```

## 第二轮与复查

`34380fa04542ec65e09ce2c3708034159b007399` 的构建与冻结前逐文件相同。三内核对照 [首轮原始摘要](frontend-fe11-first.jsonl) 和 [第二轮原始摘要](frontend-fe11-second.jsonl)，在同一快照下以每套两进程执行。第二轮增加了 5 个工作台用例，每内核 687 项。原题名顺序、失败位置、各内核范围和摘要由 [复核工具](../../scripts/frontend_acceptance/fe11_browser_audit.py) 核对。对存在未通过的完整运行，该工具输出差异并返回 1。

| 套件 | 内核 | 通过 | 失败 | 跳过 | 共计 |
| --- | --- | ---: | ---: | ---: | ---: |
| 历史 | Chromium | 1,447 | 9 | 0 | 1,456 |
| 历史 | Firefox | 1,448 | 8 | 0 | 1,456 |
| 历史 | WebKit | 1,446 | 9 | 1 | 1,456 |
| 工作台 | Chromium | 687 | 0 | 0 | 687 |
| 工作台 | Firefox | 684 | 0 | 3 | 687 |
| 工作台 | WebKit | 684 | 0 | 3 | 687 |
| 合计 | 全部 | 6,396 | 26 | 7 | 6,429 |

- 34 个首轮失败中 15 个转绿，19 个仍失败，18 个停止点也相同。原通过题有 7 个在第二轮失败。15 个新增实例通过，7 个跳过仍无该项环境证据。
- 26 个失败包括 W19 的 4 个旧题与 W08 的 2 个旧题各乘三内核、W18-618 监听器统计三次、`delivery-scope.test.mjs` 三次、Chromium 归档选项未挂载一次、WebKit 401 抢在扫描前返回一次。两份摘要均保留旧用例。详见[第二轮整改](frontend-fe11-repairs.md#fe117-第二轮回归后补修)。
- 修复观测器后，保留相同的第二轮构建和测试注册表，`decisions-cards.test.mjs` 三内核各 28/28。Chromium 的 25 个计划相关文件和 2 个行菜单文件原始结果分别 179/183、20/22。按完整题名、固定顺序、失败堆栈与实际错误文本匹配的[独立重放](../../scripts/frontend_acceptance/fe11_history_replay.py)分别 179/179、20/20。额外通过仅用于对应已执行的题名。父运行保留红项。
- 原始观察不能由通过率换算成 W 状态。还需逐条核对谁作断言、断言结果、作用域、后端以及原生端的实际响应。

### 第三轮冻结前

2026-12-29 完成 R24 至 R27 的代码与工具调整。主线产品目录、接口和后端保持一致。再次从锁定依赖构建，HTML SHA-256 为 `37231a72c4c675058c8ba6f1777ae572687d752d20666f26b03b2166394ab62d`。

| 检查 | 结果 |
| --- | --- |
| 工程检查 | 上述 16 个 npm 入口全部成功。身份预算 16 处 18 次，架构 412 文件、11 项用例，适配器外直接请求导入 0。原始快照、清单、账本、Ruff 及验收工具 148 项通过 |
| 完整预算 | `nonTerminalWithoutTasksRaw` 1,447,467/1,449,521，`workspaceWithControllers` 196,499/200,000。原 `composerStatusRaw` 与 `transcriptStore` 仍只有 7 及 10 字节余量 |
| 分包、操作历史及目录失效 | 三内核各 26/26、5/5、1/1。首屏 401 固定在活跃行已可操作时注入。另跑 `shared.test.mjs` 各 8/8，28 个断言位置 |
| 计划容量、审批输入、行高亮、目录时钟和监听器 | Chromium 与 WebKit 各 24/24，Firefox 23/24。在 `fe11_catalog_highlight.mjs:156` 等待项目 B 的快捷面板超时，独立复跑三次各 2/2，尚未确认原因。保持原超时与窗口唯一性断言 |
| 计划视口及原生滚动对照 | Chromium、WebKit 各 5/5，Firefox 3/5。W19-038 默认布局三内核均通过。强制 html 可滚动时 Firefox 外层从 240 变至 880 或 0，主线和分支都出现。纯 HTML 的 fixed 和 nested 各自有 auto 正控，contain 与 none 在 Firefox 仍穿透。未据此推断真实设备结果 |

第三轮冻结前的追加复验命令如下。各次保留退出码和 TAP，特别是独立原生滚动对照。扫描题的准备条件在临时副本中适配，历史清单与原文件不动。

```bash
export PYTHONPATH=backend:tests:scripts
.venv/bin/python -B scripts/frontend_acceptance/fe11_browser_audit.py
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  node --test --test-concurrency=2 scripts/frontend_acceptance/{fe11_panel_recovery,fe11_task_load_recovery}.mjs frontend/tests/workspace/{session-menu-loading,operation-history}.mjs
  node --test scripts/frontend_acceptance/fe11_record_recovery.mjs
  node --test scripts/frontend_acceptance/fe11_catalog_expiry.mjs
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --jobs 2 --cases --conditions --match shared.test.mjs
  node --test --test-concurrency=1 scripts/frontend_acceptance/{fe11_plan_controls,fe11_plan_capacity,fe11_approval_input,fe11_catalog_highlight,fe11_catalog_batch,fe11_directory_clock,fe11_listener_probe}.mjs
  node --test --test-concurrency=1 scripts/frontend_acceptance/{fe11_plan_viewport,fe11_scroll_compare}.mjs
done
```

## 第三轮与复查

`fc3d9bd12ff52dd9867073b24211572cf085f991` 的独立干净构建与冻结前的 HTML 摘要相同。[六次运行与所有例外](frontend-fe11-third.jsonl)的 SHA-256 为 `032aa902001b0ae8c495bc5980f2b253f398e3f897c8d83333f9a044104accc2`。以 `--current` 重建，再用 [审计入口](../../scripts/frontend_acceptance/fe11_browser_audit.py) 的 `--third` 复查原目录。原始失败使全量命令退出 1。

| 套件 | 内核 | 通过 | 失败 | 跳过 | 共计 |
| --- | --- | ---: | ---: | ---: | ---: |
| 历史 | Chromium | 1,450 | 6 | 0 | 1,456 |
| 历史 | Firefox | 1,446 | 10 | 0 | 1,456 |
| 历史 | WebKit | 1,447 | 8 | 1 | 1,456 |
| 工作台 | Chromium | 685 | 2 | 0 | 687 |
| 工作台 | Firefox | 683 | 1 | 3 | 687 |
| 工作台 | WebKit | 684 | 0 | 3 | 687 |
| 合计 | 全部 | 6,395 | 27 | 7 | 6,429 |

- 三内核各 6 个旧要求仍失败，原因见首轮。跳过条件与首轮相同。
- Firefox 历史第 125 项 W06-044 在首次连接状态读取仍在途时采样。第 168 项 W18-667 等待加载中提示超时。第 216 项在 `delivery_journeys.mjs:145` 等新标题，原等待 5 秒，常规事件刷新间隔最短 6 秒。第 385 项 W10-011、014 在移除最后一个目标后读模拟版本的空值。分开验证初始读取、事件合并、登录恢复和 403 撤权。[连接](../../scripts/frontend_acceptance/fe11_connection_refresh.mjs)、[启动时序](../../scripts/frontend_acceptance/fe11_startup.mjs)、[目录时钟](../../scripts/frontend_acceptance/fe11_directory_clock.mjs)均保留原全量失败的适用范围。
- WebKit 历史第 64 项在归档前记录到首次普通查询，第 358 项在扫描前收到 401。[归档](../../scripts/frontend_acceptance/fe11_archive.mjs)区分筛选切换前后实际发出的请求，[初始读取失效](../../scripts/frontend_acceptance/fe11_catalog_expiry.mjs)检验 401 后卸载。
- Chromium 工作台第 455 项直接选择文件时工作目录变化，已按 R28 复现。第 465 项在确认配置修订的等待处停止。Firefox 第 146 项在 H086 与 H045 的核实次序中超时。补测 [重试次序](../../scripts/frontend_acceptance/fe11_retry_order.mjs)分开拦截刷新和预检，检查被撤目标、未撤目标和零重发。保留第 465、146 项的原始超时，未将相邻问题当作唯一根因。
- 另 23 个浏览器专项按 3 个内核各执行一次。Chromium 无障碍在 125% 缩放后用键盘确认时超时，14 次针对性诊断未复现。历史补测中另有一次 Chromium 在读取完成前取到空草稿，7 次原样复查未复现。[受控资料到达](../../scripts/frontend_acceptance/fe11_catalog_denials.mjs)要求未核实期间不显示内容、核实后恢复未撤目标原文，已撤目标重新授权后为空。

### 第四轮冻结前

见 [R28 至 R36](frontend-fe11-repairs.md#fe117-第三轮回归后补修)。HTML SHA-256 为 `abdf2a40416b1458955f1e4a833c1b006b83235d8f56d3ed28fdb1d6a2a7577e`。完整工作台依赖树 199,936/200,000 字节，非任务非终端原始预算 1,446,172/1,449,521 字节。独立预算中 `transcriptStore` 只剩 10 字节。已通过 16 个 npm 入口、412 文件的传递依赖检查及 8 个配套用例、149 个验收工具测试、Ruff 与本轮脚本的 Prettier 校验。身份预算仍为 16 处 18 次引用。原始进度、清单和独立抽样证据分开核对。

| 专项 | 冻结前记录 |
| --- | --- |
| 工作台状态、上传和撤权 | 三内核各 97/97 |
| 历史目录和发送状态 | 6 文件、144 个断言行，三内核各 45/45 |
| 所属关系、触摸、键盘、浮窗、初始加载与异常 | Chromium 69/69，Firefox 68/69，WebKit 69/69。Firefox 同样在等待 W18-667 的准备提示时超时。保留 68/69 |
| W18-665 至 667、W10-011、014 的独立时序复核 | 初次排序只等待 250 毫秒。首次用浏览器时钟检查 249 毫秒仍隐藏、250 毫秒释放，后续轮询因时钟仍暂停而超时。恢复时钟再等待不完整索引，三个内核各 2/2。控制场景能检验时间边界，不能反推上述超时的唯一原因 |
| 独立 F 与输入法 | 登录及设备状态三个内核各 4/4，登录互斥用两个 422 合成响应。Chromium CDP 合成输入法 2/2，不能推导其他引擎或实机结果 |

```bash
export PYTHONPATH=backend:tests:scripts
node --test scripts/frontend_acceptance/test_fe11_architecture.mjs
node scripts/frontend_acceptance/fe11_architecture.mjs
PLAYWRIGHT_BROWSER=chromium node --test scripts/frontend_acceptance/fe11_approval_ime.mjs
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  node --test --test-concurrency=2 frontend/tests/workspace/{project-upload,delivery-boundaries,interaction-denial,personal-sync,session-menu-loading,drag-lifetime,catalog-refresh,interaction-focus}.mjs
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --jobs 2 --cases --conditions --match catalog.test.mjs,delivery-state.test.mjs
  node --test --test-concurrency=2 scripts/frontend_acceptance/fe11_{active,archive,catalog_bounds,catalog_denials,catalog_keys,connection_refresh,forced_colors,prompt_edge,retry_order,startup,upload_barrier,upload_reset,plan_viewport,directory_clock}.mjs scripts/frontend_acceptance/fe11_{plan_locks,plan_scope,plan_touch,paging_retry}.mjs scripts/frontend_acceptance/fe11_{catalog_race,focus_cycle}.mjs frontend/tests/commercial-ui/message-ownership.test.mjs
  node --test scripts/frontend_acceptance/fe11_identity_features.mjs
done
```

以上 69 项入口中的 `fe11_startup.mjs` 为增补后的时钟复核版。旧历史套件仍原样执行。计数只适用于对应运行，不把 2 项重跑累加到旧轮的通过数。

## 第四轮与复查

2026-12-29 对 `6939a5d4a4bee2fbea91fcff52ce598798ccee0e` 重新干净构建。HTML SHA-256 与冻结前相同。[第四轮原始摘要](frontend-fe11-fourth.jsonl)的 SHA-256 为 `db6d6b39a7160132fb134cf212fa6e1d8f7ff3c95b058bd11a8369998b6e47cd`。以 `--current` 重建六份原始报告，再以 `--fourth` 复查输入、输出摘要及逐题例外。两次均完整读出 6,429 项并返回 1。

| 套件 | 内核 | 通过 | 失败 | 跳过 | 共计 |
| --- | --- | ---: | ---: | ---: | ---: |
| 历史 | Chromium | 1,447 | 9 | 0 | 1,456 |
| 历史 | Firefox | 1,447 | 9 | 0 | 1,456 |
| 历史 | WebKit | 1,445 | 10 | 1 | 1,456 |
| 工作台 | Chromium | 687 | 0 | 0 | 687 |
| 工作台 | Firefox | 682 | 2 | 3 | 687 |
| 工作台 | WebKit | 684 | 0 | 3 | 687 |
| 合计 | 三内核 | 6,392 | 30 | 7 | 6,429 |

- 18 项仍停在首轮的旧计划操作、文案或高亮预期，7 项仍是首轮记录的环境限制。旧套件的失败原样保留。复验仅采用已执行到且有结果的断言。
- 历史第 1147、1148 项共 6 次，均停在 `review-order-transitions.test.mjs:175`。旧题在排序回到 recent 后两帧内要求三行仍可见。409 后的两个 H073、各目标提示已过。第四轮更换账号时撤下输入时间，仍保留原始标题，顺序随之改变。见 [R38 的目录及排序复现](frontend-fe11-repairs.md#r38-p0-换绑后的历史目录与定位)。新测在旧行退场和正式页返回两处分别取证。
- 历史 Chromium 第 125 项停在首次连接状态计数，WebKit 第 216 项等待新标题、第 358 项扫描前 401。三处均有第三轮相同停止位置，复查按原等待时限和独立时序记录。
- Firefox 历史第 218 项和额外 operations 第 34 项在核对发送边界时未等到预期警告。额外 23 组每核 766 个 TAP 实例，Chromium 和 WebKit 各 766 通过，Firefox 765 通过、1 失败。额外套件与全量可能重复，不合计覆盖率。[受控预检](../../scripts/frontend_acceptance/fe11_send_version.mjs)分别延迟点击提交和后台 GET，核对无输入版本时无写入、原草稿、停止按钮和随后一次明确发送的请求字段。准备阶段用按键捕获锁定本次预检，避免把刚结束的目录轮询当作本次 GET。
- Firefox 工作台第 76 项的审批在连续目录通知中未于 2,500 毫秒内出现。第 448 项在 `plan-mode.mjs:2031` 等待 `追加消息核对进度`。前者在后续构建三内核各三次单独复查均通过。后者另行构造陈旧控制与新目录重叠，见 [R42](frontend-fe11-repairs.md#r42-p1-核对活动轮变化)。单独重现的机制不能确定原超时只有这一个原因。

### 第五轮冻结前

[整改 R38 至 R44](frontend-fe11-repairs.md#r38-p0-换绑后的历史目录与定位)后，锁定生产构建 HTML SHA-256 为 `6c3d4a0e199f065371c1c061deb438944b1f26589c2d5b61de1019c3d16296d6`。完整工作台 199,913/200,000，非任务非终端原始 1,449,229/1,449,521，正文读取器 8,597/8,700，状态栏 7,993/8,000 字节。16 个工程入口通过，状态模块 237/237，三核专项分别 135/135，另有授权顺序各 4/4。

中间构建 0aa586f8 的 202 个实例中 Chromium 和 Firefox 各 201 通过，WebKit 全过。Firefox 丢失中性预检提示见 R44。Chromium 的 W18-712 在 interaction-denial.mjs:146 读到 0 行。旧题先令另一目标换代，拦到的 H045 可能早于拒权，随后挂起的才是真正新目录。新代次尚无 H052、H073 或 H080，旧行已撤下。保留原失败。[两种顺序](../../scripts/frontend_acceptance/fe11_denial_recheck.mjs)分别固定另一目标新旧读取，确认重授权后仍有该行、被拒行不能复现、旧草稿不恢复且无重放。旧版 fbf6ce51 叠加新探针时 22 题有 2 次通过、14 次未到达换绑前置而超时、6 次断言失败。不能把超时都算为已证明的错误操作。

```bash
(cd frontend && node --test tests/{workspace-cleanup,session-list-store,interaction-state,workspace-runtime,conversation/{reading,streaming}.test,commercial-ui/commands.test}.mjs)
for engine in chromium firefox webkit; do
 PLAYWRIGHT_BROWSER=$engine node --test --test-concurrency=2 scripts/frontend_acceptance/fe11_{catalog_binding,registration_matrix,plan_refresh,order_recheck,binding_commands}.mjs scripts/frontend_acceptance/fe11_{inspection_loading,send_version,upload_reset}.mjs frontend/tests/workspace/{project-upload,echo-identity}.mjs frontend/tests/commercial-ui/message-ownership.test.mjs scripts/frontend_acceptance/fe11_{catalog_denials,answer_scope,directory_clock,catalog_race}.mjs frontend/tests/workspace/{session-scope,personal-sync}.mjs
 PLAYWRIGHT_BROWSER=$engine node --test scripts/frontend_acceptance/fe11_denial_recheck.mjs
done
```

## 第五轮与复查

2026-12-29，候选 `e6015c029c3c1f2e615755a08203f800f76d9ffd`。从 Git 在隔离目录重新取出，依赖按锁文件核准，生产目录与第五轮冻结前逐文件相同。目录摘要 `8878d710b2824a494c961cec66f98846a0503e61b403db97b32173c9ab5c95ed`，公开文件清单摘要 `66e2e9f84bbb9c7e480e329bc27ce2047b39735f345d1e39a78d74920ecf0778`。前者含整个 dist，后者按回环服务逐项读取的路径与内容计算。

- 按本页复验入口重跑 16 个工程命令。类型、格式及身份预算通过。架构 11 题通过，413 个源文件，适配器外直接导入请求为 0。另测 [传递路径](../../scripts/frontend_acceptance/fe11_architecture.mjs) 434 个，8 个规则用例通过。矩阵 33、FE11 工具 63、构建依赖 6、领域 64、目录 218、交互 92、身份协调 11、资源 12、夹具 3、HTTP 16、恢复 17、运行时 54、性能限制 8，各自通过。全量预算通过，cleanDist 3,361,578 / 3,400,000，jsCssRaw 1,887,407 / 1,897,000 字节。上节中状态栏 JS 的预算仅余 7 字节。
- 本轮原运行按题名核对。历史 821 至 825 的 `proof-late-sync` 提取了生产预览组件却未提取 R44 后的 `activeReader`，在第一个断言之前即抛出 ReferenceError。补齐 [恢复夹具](../../scripts/frontend_acceptance/recovery-fixture.mjs)中的两个计算值和 held 输入。生产定义直接从源码提取，计时、原断言和结果阈值不变。独立复验与原失败分别统计。
- [返回与离线复核](../../scripts/frontend_acceptance/fe11_reopen.mjs)在每核运行 5 个用例。历史 502 在重开聊天标题后立即读到空白。控制读取被截住时，旧草稿不可见、编辑禁用，核对完成后原文与定位均恢复，写入次数为 0。历史 787 的 W07-070、071 一见修订号增加就期待旧账号仍在。截住新 H073 时保留新修订、账号为空，放行后整条定位与原记录仅差新修订。更换为无关的保存行再切全屏，该行完全不变。
- 历史 215 的 W17-122、156 在 5 秒内没有等到重发框消失。旧夹具 [setTargetConnection](../../rust-frontend/tests/workspace/fixture.mjs) 仅增加修订号，同代次通知按 [W22-110](../product-inventory/interactions/W22-02.md#w22-110) 合并，两个目标从上次读取开始至少间隔 6 秒才到下一次合并读取的计划时点。主线与重构都保留该间隔。[Python 事件](../../backend/codex_rc/server/events.py)实际省略离线目标，按连接变化调度。原 5 秒红项保留。受控用例区分移除与修订，先观察事件到达，再用浏览器时钟推进 350 或 6,250 毫秒，要求收到明确离线的目录、撤下重发框和原气泡。另在重试核对时让目录返回离线，最终仍只有一次原写入。
- [第五轮存档](frontend-fe11-fifth.jsonl)按相同六组题名和输入核对，合计 6,429 项，6,374 通过，48 失败，7 跳过。历史 Chromium 为 1,439/1,456，Firefox 1,440/1,456，WebKit 1,440/1,456 含 1 跳过。工作台依次为 687、684、684 通过，后两核各 3 跳过。复验使用 `fe11_browser_audit.py --fifth`。原有失败或跳过时按设计仍以非零退出。
- 48 次失败包括 18 次旧的计划和高亮预期，6 次换号后旧目录行数断言，15 次恢复夹具缺变量，3 次 W09-039 搜索过期后未撤销信号（原汇总漏列，见 [R47](frontend-fe11-repairs.md#r47-p1-正文扫描身份过期后的信号清理)），前述 215、502 各一次和 787 两次。另有 Firefox 125、358 分别在 W06-044 采样到一次刷新及待办索引 401 后等待超时，单并发重跑两个原题都通过。同组另 5 项仍在修订前夹具处失败。单独用修订后的夹具复跑 proof-late-sync，三核各 5/5。原计数保留。
- 上表外的 23 个入口在三核各跑一次。Firefox 和 WebKit 的 browser 在 [session-list.mjs](../../rust-frontend/tests/workspace/session-list.mjs) 检查临时偏好提示时失败。打开菜单后切到临时账号会撤下旧菜单。现在两次打开前均等到 H073，核对目标、代次和账号。另用[临时偏好切换](../../scripts/frontend_acceptance/fe11_temporary_menu.mjs)在换绑前打开、延后响应，直接验证旧菜单撤销且无写入。
- 修订菜单测试后的 Chromium 另有一次在 [interactions-settings.mjs](../../rust-frontend/tests/workspace/interactions-settings.mjs) 检查西区焦点时失败。从窄屏恢复桌面后，东区核对已结束，西区仍待核对，焦点在前台窗口，按钮尚未可用。现先等可用按钮，立即核对焦点。保留原断言和零写入检查。[双目标审批](../../scripts/frontend_acceptance/fe11_approval_transition.mjs)延迟西区核对，确认禁用期间不聚焦同意，随后按 Enter 场景核对同意本次焦点，按 Space 场景核对编辑器焦点、选区和草稿。与临时偏好及返回、离线合跑每核 8/8。早期 R46 构建三核 test:browser 均通过。以上均为合成测试。

```bash
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine node --test scripts/frontend_acceptance/fe11_{temporary_menu,approval_transition,reopen}.mjs
done
```

## 第六轮与复查

2026-12-29，候选 `0d716125309aa5292112d7447230da03100a826d`。从提交检出，重新核对锁文件和生产构建。与 R46 末次专项构建逐文件相同。HTML SHA-256 `8ced19b7f8ac15937a337010e2cc59a5851f28b363e416885e6e2131b84f880f`，dist 摘要 `5a3146ffeef72b44ecaa8dad571c72e2871124a5b1716fb32ab03cd86a5e860e`。16 个工程入口都通过。架构 11 题，矩阵 33、FE11 工具 64，领域 64、目录 218、交互 92、身份协调 11、构建依赖 6、资源 12、夹具 3、HTTP 16、恢复 17、运行时 54、性能限制 8。类型、未使用符号、格式、身份调用预算和全量体积预算通过。cleanDist 3,362,760 / 3,400,000，jsCssRaw 1,888,083 / 1,897,000，工作台含控制器 199,913 / 200,000 字节。

[第六轮归档](frontend-fe11-sixth.jsonl)逐组保存输入和 37 项例外。按同一题序、提交、源码与构建复算 `fe11_browser_audit.py --sixth`，仍以非零退出。历史 Chromium、Firefox、WebKit 分别通过 1,445、1,447、1,445 项，失败 11、9、10 项，WebKit 跳过 1 项。工作台分别通过 687、684、684 项，后两核各跳过 3 项，零失败。总计 6,392 通过、30 失败、7 跳过。另 23 个入口在三个内核均正常退出。以上是合成夹具的题次，不是 W 数量。

- 18 次为第 582、602、603、794、797、990 题的旧计划和高亮预期。6 次为 1147、1148 换号后继续期待旧行。2 次为 787 在 H073 核验前读取账号。复验以[新版设计](frontend-fe11.md#当前验收以新版设计为准)和账号隔离结果为准，保留旧题记录。
- 3 次为 630 搜索遇到 401 未撤销读取信号。已在 [R47](frontend-fe11-repairs.md#r47-p1-正文扫描身份过期后的信号清理)修复，第六轮不追改。修复构建通过目录 219 项，三核各通过历史偏好 12 项、工作台专项 14 项。
- Chromium 第 1162 题 W19-763 等待 requestfailed 超时。单题复跑 5/5。新增[关闭任务窗口的测试](../../scripts/frontend_acceptance/fe11_plan_dismiss.mjs)，在 H086 返回交给应用前关窗，要求请求信号撤销且无下游写入。另在 H096 已发出后关窗，核对只发一次、结果和草稿。三核各 4/4，原失败仍保留，不能仅凭重跑排除时序风险。
