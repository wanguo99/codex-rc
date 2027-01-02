# 测试体系与分域执行

[项目首页](../README.md) · [维护开发计划](maintenance-refactor-plan.md) · [发布验收](release-checklist.md)

本测试体系使用隔离状态库、合成用户/线程/请求及模拟 App Server；不连接维护部署的实际 Codex、SSH 或 FRP。永久删除及其他会话写入验收只作用于合成夹具。正式真机、授权只读、独立安全复核及实际长稳另按发布清单执行。

在 `db33abcca7e3` 上复现的[模拟传输初始化与 WebKit 上传失败](commercial-readiness-assessment.md)已修复。见[当前命令与隔离验证结果](commercial-p0-verification.md)。长稳、真机与实际部署验收仍独立记录。

<a id="devtool-checks"></a>
## 容器测试

在仓库根目录按[容器构建说明](shared-release.md#container-builder)核对工具来源。[主线 CI](../.github/workflows/ci.yml) 对[四种组合](build-framework.md#four-builds)分别执行 `test`。以下以默认发行组合 A（原版 Web 与 Python）为例。

```bash
./devtool build test -b config-origin-backend-origin-frontend
```

此命令冻结一次源码，依次执行[任务图](../configs/build/build-baseline.toml)中的五组测试。排查故障时可将 `test` 换为表中任务名。单组通过只说明该组覆盖的范围。跨组合复验须使用同一提交，分别核对回执和失败记录。历次结果见[四组合联调验收](progress/integration-four-builds.md)。

| 任务 | 主要检查 |
| --- | --- |
| `test-framework` | 宿主机运行 Devtool 配置、快照、缓存、产物和工作流的隔离测试 |
| `test-contract` | 重生成 HTTP、事件和前端类型，与本轮快照比对，检查 API 兼容性 |
| `test-integration` | 启动本轮单文件，核对 HTTPS 资源、双客户端交互、改密和重启 |
| `test-frontend` | npm 生产依赖审计、领域、体积、性能、可访问性、Chromium 和共享登录夹具 |
| `test-backend` | Python 依赖审计、Ruff 和后端全量用例 |

查看 `output/config-origin-backend-origin-frontend/build/check/inputs.json` 中的 `run`，按同一编号在 `.local/acceptance/<run>/config-origin-backend-origin-frontend/` 查找任务回执和失败附件。每次调用生成新的编号。确认测试通过时核对该次退出码和回执，避免混入其他批次的结果。

后端回归先对 `tests/` 做完整 unittest 自动发现，再为每个模块启动新的 Python 进程，按模块比较发现和实际执行的用例 ID 与次数。任何模块失败、缺失、重复或未交回结果都不会通过。每个进程使用自己的主目录和临时目录。进程间隔离可减少大量异步服务夹具累积造成的长时间回收停顿。保留原有锁时长、心跳、读取和队列上限。主线报告位于 `output/config-origin-backend-origin-frontend/target/reports/backend/python-tests.json`，失败批次在对应的 `.local/acceptance/<run>/<配置名>/test-backend/` 查找。使用 `--jobs 1` 可逐模块串行诊断。

`package` 装配上版资源后还会用独立测试客户端在打包环境再次回归。两次运行逐模块比对执行数、用例 ID 摘要、跳过数和跳过 ID 摘要，包含重复的子测试。`package` 和 `update` 均核验候选的公开 HTTPS 响应、编码与内部清单隐藏，另做升级回退演练。

## 离线协议核验

使用目标版本 CLI 在临时目录导出，不连接共享后台。记录 CLI 版本，按[协议证据表](architecture-overview.md#protocol-evidence)区分静态声明和运行验证。

```bash
codex --version
dir=$(mktemp -d)
CODEX_HOME="$dir" codex app-server generate-json-schema --out "$dir/base"
CODEX_HOME="$dir" codex app-server generate-json-schema --experimental --out "$dir/experimental"
.venv/bin/python -B scripts/verify-protocol.py --schema "$dir/experimental"
.venv/bin/python -B -m unittest discover -s tests -p test_protocol_schema.py
```

截至 `d3a47be`，0.180.0 的实验性 schema 通过 24 个客户端方法、4 个服务端请求、13 个通知与 21 组字段检查，覆盖分轮读取所需的初始页、轮次视图和延迟加载字段。0.179.0 曾通过此前的 20 组字段检查，此次未用新规则复测。普通 schema 缺少 `thread/items/read` 和 `thread/settings/update`，单独以 `--schema "$dir/base"` 运行完整检查应拒绝。分页检查跟随 `data.items.$ref`，旧版或新版定义改名均不放宽条目和时间字段要求。该检查不启用任何协议能力。0.180.0 的 `thread/compact/start`、`thread/fork` 仅核对了声明，未在真实会话执行。

## 高优先级操作回归

先安装开发依赖与三种 Playwright 引擎，构建 `frontend/dist`。每个引擎单独运行。以下命令在仓库根目录执行，建议限制测试进程内存和总时间。

```sh
set -e
npm --prefix frontend run build
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -p 'test_commercial*.py'
PYTHONPATH=backend .venv/bin/python -B scripts/probe-event-delivery.py
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test --test-concurrency=1 frontend/tests/commercial-ui/*.test.mjs
  PLAYWRIGHT_BROWSER="$engine" PYTHONPATH=backend:tests .venv/bin/python -B scripts/probe-browser-receipts.py
done
```

双页探针按临时监听端口设置登录 Cookie，创建临时 HTTPS 服务，接入合成 SSH 和 App Server。两个浏览器上下文订阅同一线程，验证同一条异步消息的两道题能分别切换。模拟终端按题号回答第二题，核对两页都只收起第二题，第一题和聊天草稿仍保留。模拟终端发送普通文字，核对两页都显示消息并保留第一题和待处理标记。在一页手动收起卡片，另一页仍显示该题。验证重新打开可以继续编辑原草稿，且没有代发响应。终端按题号回答第一题后，两页同步清除待处理标记。另发一组异步提问，在两页分别点击「关闭」。核对第一题关闭后两页仍显示第二题，最后一题关闭后两页的提示和红点消失，保留草稿且未增加原生答复或新轮次。另验证一次人工拒绝在两端完成。随后模拟创建成功但浏览器收到 404，核实按原 ID 找回线程且没有启动任务。测试不需要维护服务或真实凭据。负载报告反例由 [test_soak_harness.py](../tests/test_soak_harness.py) 覆盖，[短测](central-m7-operations.md)另行运行。

另一个双页用例在设备 A 完成发送前核验后暂停其 HTTP 请求。设备 B 先启动并完成一轮，A 放行后只能取得拒绝回执。再次人工点击产生新操作 ID。验证原生端仅收到两次启动，没有误发补充指令。

Plan 同步用例让桌面和手机视口各自登录同一个合成账号，打开同一会话并保留不同草稿。暂缓目录响应后，手机勾选、电脑取消，分别等待两个开关更新并检查旧提示消失。断言只发生两次设置写入，无新消息、启动目标或历史重读。单独执行可在上述探针命令末尾加 `BrowserProbe.test_plan_mode_between_mobile_and_desktop`。真实 HTTPS、WSS 和浏览器连接到隔离服务，原生 App Server 使用内存夹具。

菜单同步用例验证手机修改常用操作后电脑自动更新，电脑调整全部操作后手机也能看到。两端同时编辑时保留草稿，修改菜单不会触发原生操作。在仓库根目录运行 `PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_personal_sync` 还可核对旧版外观数据格式、跨工作区隔离和保存失败回滚。

目标同步用例让两个独立登录同时打开目标。模拟原生查询仍显示 0、同一秒的更新通知已带用量，核对两页显示相同的目标 Token。随后两页分别起草，手机确认替换，电脑保留未提交内容且无法提交旧版本。取消后，两页都应看到新目标和新用量。整个场景只收到一次原生目标编辑，不清除目标，不提交新消息。

## 子代理审批

在仓库根目录执行 `PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v test_child_approvals`，可独立核对主会话红点、子代理归属、审批签名、文件上下文、权限边界和终端抢先处理。

上方的双页探针还会将第二页切换到 390 × 844 的手机视口。两页在同一主会话中看到补发的子代理审批，核对来源标识、操作按钮可见性和终端处理后的同步关闭。之后模拟新审批，从一页拒绝，核对两页同步、合成目标只收到一条对应答复、另一目标没有收到答复且输入草稿保留。探针不需要真实子代理。

## 服务更新通知

在仓库根目录执行 `PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v test_service_notice`，核对发布事务、普通关停、通知超时和多个已认证工作台。无设备子协议的只读观察者不接收更新通知。上方双页 HTTPS 探针还会通过真实 WSS 发送更新通知，核对两页显示、输入焦点及无额外操作。

构建前端后可在三种浏览器分别复测手机宽度下的更新、重试和恢复。测试核对浅深主题、减少动态效果、窄屏、横屏和桌面切换。手机列表上的提示须位于标题栏，不能挤动设备筛选。测试还会模拟错误的设备列表、重复断线和 HTTP 502，核对提示不提前消失，恢复时无需手动刷新。发出升级通知后和恢复有效事件流后分别等待目标列表的 502 响应，再恢复 HTTP，允许下一次 10 秒目录轮询完成。检查草稿、焦点、输入区位置和无重复写入。

```sh
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test --test-name-pattern='a service update|list keeps update|asset refresh' frontend/tests/workspace/chat-refresh.mjs
done
```

Linux 单文件的 [`--config-template` 隔离验收](../scripts/portable-bundle-smoke.py)使用临时程序副本、临时账号和临时目录模拟准备切换，向测试进程组发送 SIGTERM 并核对关停前的通知。测试不会在输入程序旁边创建发布文件，也不操作实际服务。

## 待处理列表与慢读取

在仓库根目录构建前端后，可单独复测[待处理列表的限流与恢复](../frontend/tests/workspace/read-pressure.mjs)和[读取并发、断开与账号核验](../tests/test_read_pressure.py)。

```sh
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v test_read_pressure test_management
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test --test-name-pattern='catalog pressure:' frontend/tests/workspace-domains.mjs
done
```

重点检查旧消息读取取消后能释放名额，共享目录页的其他读者不受影响。短时繁忙时红点和草稿应保留，提交按钮应禁用。持续失败应指出设备和原因，读取恢复后清除提示。撤权时应立即移除受影响的交互，不能复用旧的核验结果。

## 多设备与创建专项回归

从仓库根目录执行，先完成下节前端构建，并在 frontend 目录安装 Playwright 的 Chromium 和 WebKit。命令使用隔离数据库和模拟 App Server，不连接部署环境。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -q \
  test_commercial_writes_interactions test_device_commands test_read_pressure \
  test_commercial_runtime_recovery test_history_read_budget
for engine in chromium webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test \
    --test-name-pattern='^(MD0:|A7:|A8:|A9:|NS07 |NS15 |MR03 |MR06 |EX01 |EX03 |EX15 |DA01 |connections: first-use|PR-12 historical|lifecycle: (browsing Linux|mobile creation))' \
    frontend/tests/workspace-domains.mjs
done
```

后端覆盖双设备审批、消息并发、读请求取消、恢复时钟和长输出读取成本。浏览器覆盖 MD0、A9、NS05、NS07、NS15、MR03、MR06、DA01、DA05、归档执行记录、分块追加、EX15 和输出分段的代表场景。执行记录 EX16 还需在两种引擎下运行下节的完整工作台。运行结果不替代[隔离原生核验](multi-device-coordination-plan.md#initial-capabilities)或 iPhone 真机证据。

## 会话列表样式与跨设备手动排序

从仓库根目录执行。浏览器测试需要先构建前端。使用临时数据库、合成目标和模拟浏览器，不发送真实 Codex 指令。

```bash
npm --prefix frontend run test:session-list
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v test_session_order
for engine in chromium webkit firefox; do
  PLAYWRIGHT_BROWSER="$engine" node --test frontend/tests/workspace/session-selection.mjs
  PLAYWRIGHT_BROWSER="$engine" PYTHONPATH=backend:tests .venv/bin/python -B scripts/probe-browser-receipts.py \
    -v BrowserProbe.test_session_order_between_mobile_and_desktop
done
```

核对从对话返回后的普通行和置顶行在浅深主题下没有常驻高亮，批量勾选和未读提示仍可辨认。覆盖同 ID 跨目标移动、长按与滚动、键盘排序、筛选保位、只读与临时连接、偏好冲突回读和多目标写入回滚。原生触摸事件模拟仅在 Chromium 使用 CDP。

分别延迟已读保存和排序保存，复测打开后立即拖动、拖动后立即读完并返回。验证排序版本递增，已读标记只写一次，新到的回复仍显示未读。用临时个人库模拟短时占用和中途撤权，另验证账号切换后，即使原账号身份仍在缓存里，旧页面的置顶请求也不能清除原有排名。

双端测试在临时 TLS 服务上使用两个报告相同会话 ID 的模拟目标。电脑先选手动排序，手机拖动后核对电脑列表，再从电脑用方向键调整并核对手机。两端刷新后顺序仍应一致，数据库应分别记录两个目标的排名，模拟 Codex 不应收到恢复会话或启动任务的请求。

## 会话勿扰、置顶与延迟通知

从仓库根目录执行。第一条只需要 Node.js，第二条使用后端测试依赖。最后一条需要先按下节安装浏览器并构建前端。

```bash
node --test frontend/tests/notification-worker.mjs
PYTHONPATH=backend:tests .venv/bin/python -B -m unittest -v test_notifications \
  test_self_enrollment.EnrollmentTests.test_same_ssh_owners_keep_independent_pins_during_shared_activity \
  test_self_enrollment.EnrollmentTests.test_same_ssh_mutes_follow_each_owner_across_devices_and_keep_approvals
node --test --test-name-pattern='^(personal:|preferences: pin |appearance: (session popup |remote mute |mute ))' frontend/tests/workspace-domains.mjs
```

用合成账号模拟共用同一台机器和同一 SSH 用户，核对各自的置顶、勿扰和待处理请求。延迟通知分别验证展示前复核与点击已显示的通知。浏览器用例等待目标的实时订阅建立后再发送模拟消息，检查勿扰时正文仍更新且没有交互弹窗。以上测试不连接真实 SSH 目标或推送供应商。

以下用例另用临时 SQLite 数据库验证首次置顶。独占锁短暂占用时只保存一次，持续占用时返回 503。等待期间若有设备先保存、会话被删除、账号变更或登录失效，原请求不能写入。其他数据库错误不重试。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B -W error -m unittest -b -v \
  test_thread_cleanup test_question_dismissals test_personal_sync \
  test_commercial_runtime_events.RuntimeEvents.test_pin_change_updates_only_its_target_on_both_owner_devices
```

## 前端

主线在 `frontend/` 保留原版工作台（A、C），在 `rust-frontend/` 保留新版工作台（B、D）。分别在各自目录执行 `npm ci` 安装锁定依赖。本节列新版测试入口。历史重放见[迁移和验证记录](progress/frontend-fe13-baseline.md)及[双前端构建记录](progress/frontend-fe13-build16.md)。

[工作台架构与代码入口](progress/frontend-architecture.md)列出当前模块及旧引用的迁移位置。按[交互矩阵](progress/frontend-matrix.md)核对功能条件、异常和后端范围。以下 npm 命令在 `rust-frontend/` 目录执行。双服务版本、分支结果和逐号反查命令见[统一验收与交接](progress/frontend-fe10.md#fe107-统一验收与交接)。

在 `rust-frontend` 构建后运行 `node --test --test-name-pattern='^chat: mobile attachment removal' tests/workspace/interaction-delivery.mjs`。用 `PLAYWRIGHT_BROWSER` 分别选择 chromium、webkit、firefox。测试混选图片和文本文件，模拟 375 像素宽、键盘弹出后可见高度 320、402 和 667 像素，以及 320 × 320 下的双图和五行草稿。双图场景先上滑让「跳到最新消息」出现，缩小可见区后确认悬浮导航没有覆盖第二张图片。先检查按钮中心和上下边缘的命中元素，再按屏幕坐标触摸，避免自动滚动掩盖遮挡。检查文字草稿保留且未发送消息。上滑后仅允许这条会话的阅读位置保存请求，其他会话写入均判失败。

[分题卡片测试](../rust-frontend/tests/workspace/question-cards.mjs)覆盖浮窗、会话内卡片、逐题答复、修改与重新打开、题目更新及四题轮换。构建后在 `rust-frontend` 目录运行 `node --test --test-name-pattern='separate question cards' tests/workspace-domains.mjs` 可单独复测。

从仓库根目录安装锁定依赖、准备 Chromium 并构建。需要三内核复验时，再在 `rust-frontend/` 执行 `npx playwright install --with-deps webkit firefox`。

```bash
cd rust-frontend
npm ci
npx playwright install --with-deps chromium
npm run build
```

| 入口 | 范围 |
| --- | --- |
| `npm run quality:architecture` | 核对退役入口、依赖方向、运行时循环、传输调用及生成类型引用 |
| `npm run test:domain` | 领域逻辑及启动流程 |
| `npm run test:runtime` | 调度与恢复、[退出与失效清理](../rust-frontend/tests/workspace-cleanup.mjs)、[查询与迟到响应隔离](../rust-frontend/tests/workspace-queries.mjs) |
| `npm run test:http` / `npm run test:recovery` | HTTP 传输与工作台请求、断线后重订和目标失权 |
| `npm run test:fe13` | 已构建的新版上执行 FE13 浏览器专项，按 `PLAYWRIGHT_BROWSER` 分别运行。 |
| `npm run test:matrix` | 核对交互矩阵和验收工具的编号、断言与异步结果处理 |
| `npm run test:baseline-ui` | 生成合成页面截图及指标，与[原视觉基线](progress/frontend-performance.md)对照。FE13.11 在 760×840 等待固定 8 像素间距时超时，报告不完整。保留此门禁，另用 [baseline-dock.test.mjs](../rust-frontend/tests/fe13/baseline-dock.test.mjs) 核对手机额外上移及键盘边界 |
| `npm run test:session-list` | 会话控制模块、分页、排序、批量、交互状态及跨设备阅读冲突 |
| `npm run test:operations` | 操作记录、人工核对、消息投递与审批异常 |
| `npm run test:accessibility` | axe 自动检查和聚焦、遮挡、搜索、窄屏交互专项 |
| `npm run test:auth-coordinator` / `test:auth-inventory` | 身份恢复与调用预算 |
| `npm run test:workspace:domains` | 按用例隔离浏览器、合成账号与服务的独立功能验证 |
| `npm run test:workspace` | 九阶段完整有状态工作台回归 |
| `npm run test:timeline` | 模拟桌面和手机发送、回显节点复用、上翻定位及连续切换。默认每端发送 100 次，另验一次结果未知 |
| `RC_TIMELINE_HEAP=1 npm run test:timeline` | Chromium 对同一批 20 个会话做三轮切换，每轮回收垃圾后采样 JS 堆、DOM、监听器和订阅。短测用于识别明显回退 |
| `RC_TIMELINE_FULL_HISTORY=1 node --test tests/workspace/history-window.mjs` | 合成 220 页、超过 35 MiB 的历史，验证收起后重读、阅读锚点、选择保护与切回原会话 |
| `npm run test:assets` | 静态资源保留，核对生产构建的 KaTeX 字形表、公式 HTML 和 MathML 输出 |
| `npm run test:browser` | 标签页、主题、项目反馈、注销、完整工作台、平台差异及横屏 |
| `npm run test:breakpoints` / `npm run test:rail-focus` / `npm run test:settings-accessibility` | 布局断点、侧栏焦点返回、设置面板与动态效果 |
| `npm run test:workspace-resources` | 连接管理、用户管理和教程的资源加载 |
| `npm run test:workspace-boundaries` | 面板失权、设置回包晚到、焦点移交及菜单与计划滑动取消。Chromium 使用 CDP 触控，其余两核使用受控 DOM 事件 |
| `npm run test:workspace-stability` | 合成工作台切换与断线恢复。默认 60 秒，用 `RC_WORKSPACE_SOAK_SECONDS` 指定时长，传入 `-- --touch` 选择触控视口。Chromium 堆样本用于诊断，持续时间以实际输出为准 |
| `npm run test:auth-baseline` / `test:interaction-performance` / `test:interaction-latency` | 固定网络、读取、几何与交互延迟基准 |

要复核[单一服务工作台的界面变化](single-service-implementation.md#界面复验)，先在 `rust-frontend/` 构建，再运行以下命令。测试使用合成会话，只有显式设置目录时才写截图。每次使用新建的临时目录，避免覆盖以前的证据。

```bash
screenshots=$(mktemp -d)
CODEX_RC_SCREENSHOT_DIR="$screenshots" PLAYWRIGHT_BROWSER=chromium npm run test:accessibility
printf '%s\n' "$screenshots"
```

独立领域测试可选择单个用例，不需要运行前序用例：

```bash
node --test --test-name-pattern='lifecycle:' tests/workspace-domains.mjs
node --test --test-name-pattern='interactions:' tests/workspace-domains.mjs
node --test --test-concurrency=1 tests/workspace/{history-availability,task-progress,echo-identity,timeline-cache,reading}.mjs
PLAYWRIGHT_BROWSER=firefox npm run test:workspace:domains
PLAYWRIGHT_BROWSER=webkit npm run test:workspace:domains
```

GitHub CI 中 `test:operations` 或 `test:workspace:domains` 失败时，先看运行摘要里的失败用例名和栈位置。需要完整上下文时下载本次运行的 `operations-<重试序号>` 或 `workspace-domains-<重试序号>` 附件，搜索 `not ok `。这两组 TAP 报告保留七天。

用例清单见 [workspace-domains.mjs](../rust-frontend/tests/workspace-domains.mjs)。入口按顺序导入测试模块，可直接运行单个文件，例如 `node --test tests/workspace/personal-sync.mjs`。覆盖会话目录与分页、消息与流式显示、设备与连接、偏好、审批、会话管理、目录浏览、账号、布局及无障碍等。每个用例通过 `withWorkspaceFixture` 创建独立回环静态服务、浏览器上下文和合成 HTTP/WSS 状态，退出释放资源。`loginWorkspace` 核对强制改密前不读取私有目录。独立短测试不替代完整回归。

完整工作台有状态流程拆为 `tests/workspace/` 下的九个阶段：`session-list` → `shell` → `catalog-chat` → `preferences-commands` → `interactions-settings` → `lifecycle` → `recovery-markers` → `account-devices` → `registration`。各场景接收显式公共上下文；模拟状态通过同一夹具管理。原完整流程、操作次数、安全及未知结果核对断言继续按原顺序执行；如需定位阶段，可通过以下命令运行指定阶段及必要的前序阶段：

```bash
npm run test:workspace -- --through lifecycle
```

这是有状态前缀，而不是从空环境独立执行后半段；只在全部九阶段通过时打印完整工作台通过。独立用例使用前面的 `--test-name-pattern`。

## 后端

`tests/catalog_fixture.py` 持有隔离双目标、匹配/不同所有者与合成原生协议夹具。下列 47 个目录测试按职责划分。

| 文件 | 数量 | 职责 |
| --- | ---: | --- |
| `test_catalog_queries.py` | 8 | 目录、分页、读取预算、搜索 |
| `test_catalog_authorization.py` | 9 | 所有者/设备授权、连接代次及撤权 |
| `test_catalog_journal.py` | 6 | 操作日志、未知结果及防重 |
| `test_catalog_lifecycle.py` | 9 | 创建、归档、删除及批量生命周期 |
| `test_catalog_controls.py` | 9 | 消息控制、设置、偏好 |
| `test_catalog_events.py` | 6 | 待交互、WSS、推送与增量事件 |

自助登记及 SSH-only 套件复用同一 `FakeWire`，不依赖其他测试文件的类或顺序。每个测试仍使用各自临时库与独立原生模拟连接。

在仓库根目录执行：

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -p 'test_catalog_lifecycle.py' -v
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -p 'test_catalog_*.py' -v
PYTHONPATH=backend .venv/bin/python -B -W error -m unittest discover -b -s tests -v
```

构建和 CI 将 Python 告警视为错误，使用 unittest 的缓冲模式，仅在用例失败时显示捕获的输出。负向用例仍核对错误状态和诊断。Starlette TestClient 使用 requirements-test.txt 中的测试依赖，单文件构建将它们隔离到测试路径。Linux 只排除 Windows 宿主适配器，仍测试 Windows SSH 目标。打包器、候选帮助、制品信息、配置检查、服务探测与备份验证若成功却写入标准错误，构建会失败。

Linux 单文件冒烟还会核对新候选首次运行和重启的服务日志，包括带颜色的终端输出。发现告警、错误、异常堆栈或缺少正常关闭记录时验收失败。首次运行含一次性口令，禁止输出原始控制台内容。正常退出仅通知单文件父进程，由其转发 SIGTERM。更新通知到达并关闭 WSS 后，先释放客户端 HTTPS 连接，再等待进程退出。

复查更新构建时，单独核对历史程序读取制品信息和导出静态资源时的标准错误。旧程序的诊断归属于对应的历史制品，不能据此宣称整个更新流程零告警。用修复后的程序作为上一版再做一轮完整更新构建，检查包括准备阶段在内的全量日志。

单域测试用于调试；提交和发布验收保留全量发现、Ruff、构建及契约检查。测试拆分不改变运行 API、配置、数据库或依赖。

## 本地工程质量检查（M6.3）

本地质量检查可在 `frontend` 目录运行。完整验证见[容器测试](#devtool-checks)。交互性能和延迟夹具与产品组件共用 TypeScript 检查。

```bash
cd frontend
npm run quality:types
npm run build
npm run quality:budget
npm run test:fixture-assets
npm run quality:performance
```

- `test:fixture-assets` 对照生成的 v2 契约核对浏览器夹具的部署字段、消息上限和终端默认值，同时验证接收的文件字节和浏览器测试期间的静态资源快照。
- `quality:types` 使用 Vue TypeScript 的两个未使用项检查选项，模板引用通过命名 `useTemplateRef` 或明确的绑定函数接入原焦点及滚动逻辑，不通过忽略诊断或关闭类型检查消除误报。
- 工作台 Markdown 只允许显式 HTTP(S) 链接和尖括号链接。生产构建仅对 markdown-it 的 linkify-it 导入提供空构造器，省去禁用的裸网址匹配器。升级解析器或启用自动链接前须重新审查此构建规则。构建后分别以 `PLAYWRIGHT_BROWSER=chromium` 和 `PLAYWRIGHT_BROWSER=webkit` 执行 `node --test --test-name-pattern='chat: streaming Markdown' frontend/tests/workspace-domains.mjs`，核对流式和完成态的链接、图片、危险协议、复制和表格。
- 生产构建在确认 highlight.js 中的 JavaScript 语法工厂与 TypeScript 依赖的工厂源码一致后复用这段代码，两种语言仍分别注册。升级依赖后如遇到构建校验失败，需重新核对两份语法实现。上述流式 Markdown 测试同时验证 JavaScript 字符串和 TypeScript 接口关键字高亮。
- `quality:budget` 在干净 dist 中同时检查独立分块和完整依赖。基础启动上限为 10,000 B，登录相关独立资源 gzip 合计 90,000 B、工作台 190,000 B、含控制器的工作台 200,000 B、数学渲染 100,000 B，单个 JS 原始大小 507,000 B，干净构建合计 3,400,000 B。小于压缩门槛的文件按原始大小计。不要在包含旧版指纹的线上目录执行。
- 浏览器页面的 JS/CSS 原始大小上限为 1,751,400 B，包含按需加载的流程图控件。绘图使用独立 Worker，原始上限为 155,000 B。预览控件与 Worker 合计 gzip 上限 68,000 B。计入 Worker 后全部 JS/CSS 原始上限为 1,895,400 B。剔除独立终端和图片查看器后的上限为 1,521,250 B。占用检查单独按需加载，原始上限 5,500 B，gzip 上限 2,900 B。 包含手机命令键盘的独立终端按需加载，原始上限 370,800 B，压缩传输上限 97,500 B。含消息与终端状态控制器的工作台合计压缩上限 200,000 B。
- 子智能体、任务目标、工作计划共用按需加载模块，原始上限 41,500 B，压缩传输上限 14,900 B。菜单编辑器只在编辑或排序时加载，原始上限 10,500 B，压缩传输上限 4,900 B。输入区计时与模式切换单独计量，原始上限 8,000 B，压缩体积仍计入工作台 190,000 B 限额。更新步骤与账号设置由两个入口共用 `planControls` 按需模块，原始上限 11,000 B，压缩传输上限 5,250 B。「应用到原会话」的确认界面按需加载，原始上限 7,000 B，压缩传输上限 3,600 B。为等待状态、回执与按原 ID 查询预留 1,600 B。剔除任务进度、菜单编辑器、输入区计时与模式切换、计划设置与重新接入、终端和图片查看器后，原始大小上限 1,449,521 B。两项非终端预算都含移动侧栏手势的 650 B。详见[预算脚本](../frontend/scripts/check-build-budget.mjs)。
- 构建后在 `frontend` 运行 `node --test --test-name-pattern="right swipe|scrolled menu" tests/workspace/task-progress.mjs tests/workspace/plan-mode.mjs`，检查菜单入口和直接入口、滑动中原菜单可见且不能点击、短滑取消、连续两次右滑、滚动位置、焦点以及编辑和待提交保护。
- 构建后在 `frontend` 运行 `node --test tests/workspace/session-menu.mjs`，检查手机全屏菜单、电脑端两行预览与展开、常用按钮位置、拖动、键盘调整、独立保存、空列表和小屏编辑。项目根目录运行 `PYTHONPATH=backend:tests .venv/bin/python -B scripts/probe-browser-receipts.py -v BrowserProbe.test_session_menu_between_mobile_and_desktop`，通过临时 TLS 服务和模拟目标核对同一账号双向同步、并发冲突和零原生操作。浏览器选择沿用 `PLAYWRIGHT_BROWSER`。
- 真机复测时，用合成会话分别从顶栏「…」和聊天页左滑进入菜单。检查竖屏、横屏和短屏下的安全区、长目录换行、滚动到最后一项和「常用操作」的单手点按。确认手机无需展开，纵向滑动不会触发返回。从菜单打开计划后右滑两次，应依次回到原菜单和原对话，滚动位置和草稿保留。
- 构建后在 `frontend` 运行 `node --test --test-concurrency=1 tests/workspace/plan-mode.mjs tests/workspace/task-progress.mjs tests/workspace/session-scope.mjs tests/workspace/connections.mjs`，验证浮窗三按钮等宽同排、小屏确认和取消、状态变更阻止提交、卸载超时提示、浮窗与输入区模式开关同步、按入口逐级右滑返回、浮窗位置和草稿保护、阶段编号、完成勾选、上次阶段折叠、终止时保留未完成项、任务目标、弹窗关闭与回执交接、置顶配色和分割线。后端在仓库根目录运行 `PYTHONPATH=backend:tests .venv/bin/python -B -m unittest test_collaboration test_plan_proposals test_plan_workflow test_task_progress test_sessions test_goal_files test_goal_attachments test_goal_replacement test_plan_tool test_plan_tool_api test_plan_release_api test_plan_release_scan test_history_channel`，使用合成会话和模拟原生文件系统，覆盖长目标确认、重放、授权隔离、回读校验和并发变更。重新制定目标另测旧操作指纹兼容、版本冲突、空闲核验、在途消息、原生队列和派发前状态变化。另用计划工具设置验证隔离读通道、固定写入键、版本冲突、账号切换、待核对回执和重复点击。「应用到原会话」另覆盖活动目标、待交互、排队、旧扫描、跨端占用、等待时出现新任务、卸载后手动恢复与草稿保留。真实协议配合模拟模型的结果见[计划工具设置的隔离验证](mobile-plan-goal-flow.md#计划工具设置的隔离验证)。
- 构建后在 `frontend` 运行 `node --test --test-name-pattern=flowcharts tests/workspace-domains.mjs` 可单独验证流程图。覆盖普通消息和未闭合代码块零绘图资源、增量完成、主题切换、源文复制、横竖屏适应、历史消息、非法内容、外部资源、切换目标取消以及绘图线程不可用。
- `quality:performance` 执行固定五场景各三次，保留原强制身份、请求顺序、授权、原生写入及分页断言，再核对每个样本请求预算：启动最多 24、发送最多 10、审批打开最多 20、确认最多 22、普通跨目标读取最多 16；健康启动身份一次，普通读写额外零次。报告中位和最大耗时，不将主机调度/公网页面等待时间作为固定硬阈值。交互几何与延迟仍用既有两个专项，保留 12 次无关 revision 变化最多 2 次详情读取的门槛。
- 工作台模拟静态服务启动时冻结当前 public dist，测试中的 reload 不受后续本地构建覆盖影响；仍建议先构建完再开始验证。新增独立测试冻结文件与后续变更，以及会话目录刷新中断显式续页时同范围保留一页深度，以及按钮点击恰好与刷新事件重叠时只在健康刷新后完成该次请求。错误或撤权、查询改变及连接代次改变仍丢弃旧读取；不自动重放操作，不唤醒历史会话。

性能、浏览器故障与实际发布证据见[维护计划](maintenance-refactor-plan.md)，所有测试仍在回环独立模拟环境执行。


## M7 局部自动无障碍与合成重启验收

构建后运行独立合成工作台（只使用夹具数据和回环端口）：

```bash
npm --prefix frontend run build
npm --prefix frontend run test:accessibility
PLAYWRIGHT_BROWSER=firefox npm --prefix frontend run test:accessibility
PLAYWRIGHT_BROWSER=webkit npm --prefix frontend run test:accessibility
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 90 --fault-interval 30 --restart-every 1 --result .local/asgi-smoke.json
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 300 --fault-interval 30 --restart-every 4 --slow-target-ms 250 --result .local/asgi-slow.json
```

[axe-core 扫描入口](../frontend/tests/workspace-accessibility.mjs)使用 WCAG 2.0/2.1 A/AA 标签，覆盖登录、桌面列表、连接管理、桌面与移动聊天、异步提问、手机导航抽屉、设置和会话菜单共 13 个场景。另有 8 项[实际控件检查](../frontend/tests/workspace/accessible-controls.mjs)，覆盖方向键与空格选择、前台面板与审批浮窗的焦点隔离、独立终端与设置、额度弹窗的避让、截断消息的历史搜索、弹窗延迟加载、加载失败和窄屏手动扫描。任何明确违规导致失败。`incomplete` 单独报告，不计为通过，也不代表真机、屏幕阅读器或正式无障碍复核。

合成重启重新创建同一隔离数据库的应用、HTTP 路由及 WSS 连接，不复活已关闭运行时，不修改真实服务。检查短测 `complete=true`、`errors=[]` 且 `faults`、`runtimeRestarts`、`staleWrites`、`revocations` 均非零。还需单独核对事件有效样本和构建身份。长稳仍按[正式发布清单](release-checklist.md)执行。容器测试执行 Chromium 无障碍检查、操作回归、共享登录与终端验证和双页回执探针。故障注入及长稳单独执行。

五分钟慢目标场景每 30 秒注入一次故障，在第 150 秒和第 270 秒重建应用。夹具通过普通连接接口重连，初次连接也占用[每目标五分钟四次的额度](../backend/codex_rc/server/runtime.py)。如果将这组参数中的 `--restart-every` 改成 `2`，同一目标在第 210 秒会发起第五次连接并收到 HTTP 429。保留服务限额和夹具对 HTTP 202 的检查。两组短测的样本分别统计，见[单一服务验收记录](single-service-implementation.md#验收记录)。

<a id="history-output-probe"></a>

### PR-12 历史输出读取复测

先构建前端。两组夹具分别验证 HTTP 到隔离 SSH 的输出读取、浏览器分段展示。均不连接业务设备。耗时仅供本机比较，JSON 字节不含网络帧开销。报告模式单独运行以显示计数，常规测试保留断言。

```bash
CODEX_RC_REPORT_HISTORY_BUDGET=1 PYTHONPATH=backend:tests .venv/bin/python -B -W error -m unittest test_transport.TransportTests -k history_output
for engine in chromium webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test --test-name-pattern='PR-12 historical' frontend/tests/workspace-domains.mjs
done
```


### 共享登录隔离回归

构建前端后执行 `PYTHONPATH=backend .venv/bin/python -B -W error scripts/test-shared-login.py`。使用临时证书、临时用户和回环 HTTPS，分别在 Chromium、WebKit 同一浏览器上下文内并发登录，验证仅一个成功、刷新共享登录和跨页退出。另以 `npm --prefix frontend run test:tabs` 验证迟到替换、旧链接和账号填充。接口变更显式核对登录版本及设备头，其余兼容基线不变。

### 终端传输

`PYTHONPATH=backend:tests .venv/bin/python -B -W error -m unittest -b test_terminal test_transport test_auth_route_gate test_lan test_registry_vault` 覆盖独立回环 SSH PTY、原生模拟服务、设备和目标校验、过期代次、重复握手、撤权、背压、目录及原连接存活。PTY 夹具只回显合成字节，目录启动测试使用本机临时目录及无副作用的 pwd。关闭开关可单独停用终端。

构建后可运行 `PYTHONPATH=backend .venv/bin/python -B -W error scripts/test-shared-login.py --terminal`。默认运行 Chromium、WebKit，容器 CI 只设置 `PLAYWRIGHT_BROWSER=chromium`。先让不同账号并发登录，验证同一身份、刷新、跨页退出和关闭开关时的直连拒绝。再通过临时 HTTPS 页面打开真实 xterm，用独立 WSS 经 Codex RC 连接回环 AsyncSSH 回显 PTY。验证收到合成回显、命令键盘输入和回车、系统输入与回车后收起键盘、恢复命令到达回显终端且不覆盖剪贴板、收起再开无新增认证、服务端退出后终端移除、模拟 App Server 没有收到 turn/start。回显终端只返回输入字节，不执行恢复命令。测试程序不接受外部目标。

在 `frontend` 运行 `node --test --test-concurrency=2 tests/workspace/{terminal,terminal-keyboard,task-progress,plan-mode,mobile-interactions}.mjs`，可用 `PLAYWRIGHT_BROWSER` 分别选择 chromium、webkit、firefox。测试菜单顺序、最后一个终端结束后隐藏提示、迟到的目录页、刷新状态不创建 PTY、键盘互切、输入法选字、重复回车保护和旋转后的可见范围。Chromium 用浏览器触摸事件检查右滑的命中位置，其他引擎用合成手势。浏览器测试不覆盖真机输入法和系统边缘手势。


### 2026-12-21 原生失败后的续发

- Linux 上的官方 App Server 0.179.0 在临时工作目录、HOME 和 CODEX_HOME 中使用仅监听回环的模拟 Responses 提供方。首轮持续返回 HTTP 403 和 HTML，原生重试结束后，turn/completed 与 thread/turns/list 一致报告 failed，thread/read 返回 systemError。同一线程第二次显式 turn/start 后模拟服务返回成功，thread/read 回到 idle。无真实账号、业务会话或外部模型调用。
- `tests/test_catalog_controls.py` 校验错误摘要、无附加错误码、额度提醒、待交互、过期轮次及操作 ID 防重。浏览器用 `delivery: native failure` 与 `delivery: a live failure` 验证历史和实时气泡、纯文本转义、下一轮与禁止自动重发。
