# 交叉核查与验证边界

对照主线 `d2af81d9` 和 Rust `f4d78516`。验证记录日期为 2026-12-27。由 [生成工具](../../scripts/feature-inventory/build.py) 输出，维护入口见 [编写约定](AUTHORING.md)。

[核查范围](coverage.md) · [批次原始登记](runs.psv) · [去敏摘要](results.json) · [测试注册位置](tests.csv) · [逐项关联](evidence.csv) · [待核实明细](open.csv)

## 证据读法

本轮环境为 Linux x86_64，Python 3.13，Node.js 22，Codex CLI 0.180.0。使用隔离测试账号、临时目录、合成模型或模拟响应，永久删除只核查合成测试。没有接管真实用户会话或操作生产服务。真实 Linux、跨平台模拟和未运行项必须分别判读。

- Python 发现 1001 项，通过 992 项，9 项跳过。通过与跳过按模块、类和方法匹配。Rust 具名测试 18 项通过。
- 前端有 441 处 TAP 注册，领域等分组实际执行 202 项，工作台 374 项，共 576 项。参数化测试按标题或唯一最长固定前缀关联。工作台已导入通知工作线程用例，单独复验不再累加。另有单独运行的浏览器场景和 6 个跨端回执探针。
- 保留具名用例和参数组的对应关系。单独脚本只记录整组通过。间接导入或仅有辅助代码时按实际证据降低等级。未运行指本批没有可对应的运行记录。一次通过不能外推到同功能全部保护分支。Rust 拒绝测试通过只能证明该项拒绝行为。
- [逐项测试表](evidence.csv) 用同一编号关联多个来源。[用例登记](tests.csv)的功能编号合并了声明处的区段关联和用例内部的直接引用。用例通过只说明该测试自身的断言成立，与具体功能的关联强度另见关联限制。若无直接测试，主表明确标记。批次说明是执行摘要，不要求在生产目录运行。完整日志和运行时数据均未收入仓库。

## 验证批次

原版 Rust 冒烟在排序方法上失败。补测、排序和外观探针分批列出。主线 `d2af81d9` 上，工作台原入口串行与按 34 个文件分组运行各通过 374 项，含原先波动的触摸排序用例。手机交互文件在 Chromium、WebKit 和 Firefox 各通过 3 项。打包及发行专项 27 项包含于 Python 回归，以上重跑不另计用例。三种浏览器各自执行主线六个跨端场景，均通过。上轮计划同步首测超时保留在[历史记录](updates/7fa96714.md)。

**较早批次的触摸排序有波动。** `3e168c4a` 的两组前端测试曾在构建完成前启动，缺少静态目录。构建完成后的 Chromium 工作台串行运行 374 项，通过 373 项、超时 1 项。按相同 34 个文件分组重跑全部通过。触摸排序单独跑一次通过，随后 10 次里有 1 次同处超时。`d2af81d9` 的[分页对照](../../scripts/feature-inventory/probe-touch-order.mjs)确认，列表可以在提前读取下一页后有 4 行。此时置顶两行顺序与刷新保存仍正确，原测试要求的 3 行总数不再成立。详见[本轮分析](updates/d2af81d9.md)。原始失败和额外复测不相互抵消，用例声明只统计一次。

| 批次 | 范围与环境 | 结果 | 命令或方法 | 观察及限制 |
| --- | --- | --- | --- | --- |
| PY | 主线 · Linux 隔离回归 | 通过并有跳过 | `python -B -W error -m unittest discover -b -s tests -v` | 发现 1,001 项，通过 992 项，9 项需 Windows 本地环境而跳过。按测试类和方法核对 |
| PACKTEST | 主线 · d2af81d9 · 发行专项 | 通过 | `PYTHONPATH=backend:tests python -B -W error -m unittest -v test_build_diagnostics test_binary_release test_linux_release` | 本地共 27 项，计入 Python 全量用例。包含正确前版标记与内容异常的对照。主线文档中 22 项为另一批运行 |
| EARLY | 共享前端 · 3e168c4a · 构建尚未完成 | 环境准备失败 | `与 WEB 和 WSPREV 相同` | 首轮操作夹具 48 项和工作台 373 项在 dist 可用前启动，因缺少构建目录未进入对应业务断言。完整构建后重跑两组，只将具备前置条件的整组结果计入执行数 |
| WEB | 共享前端 · Node 与浏览器夹具 | 通过 | `npm --prefix frontend run test:domain、test:session-list、test:auth-coordinator、test:auth-inventory、test:assets、test:fixture-assets、test:operations` | 6 组 TAP 共通过 202 项，另有身份调用预算 17 处、19 次调用或引用 |
| WSUI | 共享前端 · d2af81d9 · Chromium 工作台分组 | 通过 | `按 frontend/tests/workspace-domains.mjs 的 34 个导入文件执行 node --test --test-concurrency=5` | 262 处工作台声明及导入的工作线程，374 项全部通过。核对各组标题和声明位置，串行及定向复测不重复计入总数 |
| WSSERIAL | 共享前端 · d2af81d9 · Chromium 串行工作台 | 通过 | `npm --prefix frontend run test:workspace:domains` | 按原入口逐个运行，374 项通过，包括此前偶发超时的触摸排序用例。核对与分组运行的所有标题，不重复统计。旧批次异常见 WSPREV 与 TOUCH |
| DRAFT | 共享前端 · d2af81d9 · 手机交互 | 通过 | `PLAYWRIGHT_BROWSER 分别设为 chromium、webkit、firefox 执行 node --test frontend/tests/workspace/mobile-interactions.mjs` | 每种引擎通过 3 项，包含返回原会话、输入框启用后草稿内容一致、没有命令、交互与生命周期写入的断言。使用模拟手机视口 |
| WSPREV | 共享前端 · 3e168c4a · Chromium 工作台夹具 | 未通过 | `npm --prefix frontend run test:workspace:domains` | 262 处工作台声明及导入的工作线程，合计 374 项。构建后串行运行 373 项通过，1 项触摸排序等待固定三行超时。见 TOUCH 与 PAGING。构建前误启动的记录见 EARLY |
| WSREPEAT | 共享前端 · 3e168c4a · Chromium 分文件重跑 | 通过 | `按 frontend/tests/workspace-domains.mjs 的 34 个导入文件执行 node --test --test-concurrency=5` | 核对串行与分文件执行的所有标题和测试注册位置，分文件 374 项全部通过。串行失败单列 WSPREV，重跑不累加执行数 |
| TOUCH | 共享前端 · 3e168c4a · Chromium 定向复测 | 复测有波动 | `node --test --test-name-pattern="^session touch:" frontend/tests/workspace/session-selection.mjs` | 单独执行 1 次通过，随后连续 10 次中 9 次通过、1 次在第 191 行等待 5 秒后超时。另在隔离副本只加失败观测，22 次中复现 1 次，页面已有正确置顶次序和第四条历史记录，刷新后次序保留 |
| PAGING | 共享前端 · 独立分页对照 | 通过 | `PLAYWRIGHT_BROWSER=chromium node scripts/feature-inventory/probe-touch-order.mjs` | 同一组置顶行经触摸调整，未分页时 3 行、加载历史后 4 行。均只写一次且返回 200，刷新后置顶顺序正确，无额外命令和生命周期写入。只在 3 行时符合原测试总数条件 |
| SW | 共享前端 · 工作线程夹具 | 通过 | `node --test frontend/tests/notification-worker.mjs` | 工作台已导入同一项，单独复验通过，不重复计数。核实设备绑定、通知显示与打开。未向真实推送服务投递 |
| BROW | 共享前端 · Chromium 浏览器夹具 | 通过 | `npm --prefix frontend run test:browser` | 共享登录、主题、反馈、退出，9 个工作台阶段及平台、旋转、键盘和移动输入场景。Windows 仅模拟目标 |
| UX | 共享前端 · Chromium 合成环境 | 通过并保留待复核项 | `npm --prefix frontend run test:auth-baseline、test:interaction-performance、test:interaction-latency、test:accessibility、test:timeline、quality:performance` | 身份、交互、长消息和本地调用预算通过。无障碍检查带有 incomplete 项，颜色对比和标签等仍需人工检验，延迟只反映本机 |
| BUILD | 主线 · 独立源码归档 | 通过 | `ruff check 和 ruff format --check 检查 backend tests scripts，前端 npm ci --offline --ignore-scripts --no-audit --no-fund 后执行 format:check、quality:types、build、quality:budget` | 251 个 Python 文件格式与静态检查、前端格式与严格类型、Vite 7.3.8 构建、静态压缩和体积预算通过。干净资源共 3,311,373 字节 |
| ASSET | 主线 · Chromium 跨版本夹具 | 通过 | `node frontend/scripts/prepare-portable-release.mjs 后运行 frontend/tests/portable-upgrade.mjs` | 从 7fa96714 升至 d2af81d9，保留 28 个旧资源。延迟加载、Service Worker、重连、草稿与新标签确认通过。开发基线资源兼容实测与正式版指定前序升级分开 |
| STAMP | 主线 · 隔离前端构建 | 通过 | `PYTHONPATH=backend python -B scripts/feature-inventory/probe_predecessor.py <初始版 dist> <前版 dist> <新版 dist>` | 分别用 427337c0、7fa96714、d2af81d9 三份构建，核对打包前后首页，8 种异常均被拒绝。三份输入首页保持原样。只验证构建清单和校验函数，未运行发行包 |
| SAMPLE | 共享前端 · Chromium 本机运行 | 通过 | `node frontend/tests/workspace-read-samples.mjs` | 3 组切换和增量渲染各 100 个正式样本，另各 5 个预热样本。无命令写入，仅作观测 |
| LOGIN | 主线 · Linux 和双浏览器 | 通过 | `python -B -W error scripts/test-shared-login.py --terminal` | Chromium 与 WebKit 通过 HTTPS 并发登录、重载、退出及隔离 WSS SSH PTY 回显、重开验证。WebKit 不等同于 macOS 实机 |
| RCPT | 主线 · 双端隔离 HTTPS | 通过 | `PLAYWRIGHT_BROWSER 分别设为 chromium、webkit、firefox 执行 python -B -W error scripts/probe-browser-receipts.py -v` | 每种浏览器 6 项通过，覆盖会话排序、菜单同步、目标用量与空闲重拟、计划切换、预检后另一端完成轮次和创建回执丢失。按 6 个独立声明计数 |
| EXTRA | 共享前端 · WebKit 和 Firefox | 通过并有跳过 | `PLAYWRIGHT_BROWSER 分别设为 webkit、firefox 执行 node --test --test-concurrency=1 frontend/tests/workspace/session-menu.mjs frontend/tests/workspace/session-selection.mjs` | 各 17 项，分别通过 16 项并跳过仅 Chromium CDP 可执行的触摸测试。重复覆盖不累加到 TAP 声明或执行总数 |
| TIMEOUT | 主线 · 真实时钟和合成传输 | 通过 | `PYTHONPATH=backend:tests .venv/bin/python -B scripts/feature-inventory/probe_order_timeout.py` | F21-120 的两个隔离用例。整组到 20.008 秒返回 503，满载时等待 772 毫秒返回 429。并行读取空闲目标仍成功，拒绝时不改偏好，名额最终全部释放 |
| LIMIT | 主线 · 内存 ASGI 与两个模拟账号 | 通过 | `PYTHONPATH=backend:tests .venv/bin/python -B scripts/feature-inventory/probe_order_limits.py` | 9 例。读取前离线、保留缓存换号、两种容量并集、最后观测换号及退出、安全整数上限均为 409，读取中连接异常为 503。拒绝时主库偏好、修订及管理器唤醒不变。另验证新增会话占据首位，隐藏行留在原位，响应 200。未统计实际 WSS 帧 |
| UPGRADE | 主线 · 临时私有目录与合成数据库 | 通过 | `PYTHONPATH=backend:tests .venv/bin/python -B scripts/feature-inventory/probe_upgrade.py` | 结构 20 至 25 各测无个人库及带已提交 WAL 的个人库。21 至 24 共 8 组准备成功且拒绝覆盖，20 与 25 共 4 组拒绝。未激活、未接触实际部署 |
| APPEAR | Rust · Linux 隔离服务与 Chromium | 证实不兼容 | `PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_appearance.py "$RC_BIN"` | 9 次独立设置提交均通过主线模型校验，Rust 全部返回 422 且设置未更新。终端页签隐藏，2 项粘贴设置跳过。主题请求只保留任一菜单字段仍为 422，同时省略才返回 200。用旧修订再次核对，原版整包返回 422，去除两项返回 409，最终修订为 1 |
| EVENT | 主线 · 隔离事件探针 | 通过 | `python -B scripts/probe-event-delivery.py` | 投递缺失可检出，单目标故障后其余目标继续接收，所有者隔离及监听释放通过 |
| SSH | 主线 · Linux 原生 CLI 与隔离 SSH | 通过 | `python -B -W error scripts/verify-isolated-ssh.py` | 验证隔离的 App Server、StreamLocal 和原生 CLI 代理，只读，不创建会话或轮次 |
| REC | 主线 · Linux 同机恢复演练 | 通过 | `python -B scripts/platform-recovery-rehearsal.py，source 与 destination 分开并显式 --allow-same-host` | 10 项检查，包含私有副本、撤权、写入排斥和不重放。未实施跨系统恢复 |
| SOAK | 主线 · ASGI 模拟短测 | 通过 | `python -B scripts/soak-asgi.py --seconds 300 --fault-interval 30 --restart-every 4 --slow-target-ms 250 --result <临时文件>` | 300.009 秒，5 个用户、10 个目标、10 个模拟客户端、7 次故障、2 次运行时重启。880 次预期投递中匹配 600、合并 280，未决、超时、重复及意外投递均为零。仅覆盖五分钟模拟运行 |
| SCHEMA | 主线 · Codex CLI 0.180.0 | 通过 | `独立目录内 codex app-server generate-json-schema --experimental 后执行 python -B scripts/verify-protocol.py --schema <目录>` | 24 个 RPC 方法、4 个服务端请求、13 种通知和 21 组字段契约通过。仅核查生成声明 |
| API | 双基线 · 契约与生成物 | 通过 | `python -B scripts/check-api-compat.py、python -B scripts/export-rust-schema.py --check，临时导出 OpenAPI、WSS 和前端类型` | HTTP v2 兼容检查、Rust SQL 对照通过。主线 3 份生成物再生成后字节一致，声明未涵盖的约束仍按运行代码核对 |
| RS | Rust · Linux x86_64 | 通过 | `sg docker -c "bash scripts/container-build-rust.sh build" 在干净合并副本内执行，运行 cargo fmt --check、clippy --frozen、test --frozen 及 build --release --frozen` | 18 个 Rust 测试通过。产物包版本 0.0.4，嵌入 0.0.5 工作台。Linux x86_64 程序 SHA-256 为 41de531ca142465f35f4a66c6f58843528430b1ef36f7a5665c3f84f0d59b280 |
| SMOKE | Rust · Linux 二进制、模拟 SSH 与 Chromium | 未通过 | `python -B scripts/test-rust-server.py <可信隔离二进制> --browser --native --proxies` | CLI、HTTPS 与基础登录检查已执行。原版路由核验要求匿名请求返回 401，PATCH /api/v2/session-order 实际为 405，断言中止。未把后面的子场景记为本批通过 |
| SUPP | Rust · 独立补测与契约比对 | 通过 | `PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_routes.py "$RC_BIN" --native --proxies` | 逐项比对 114 个匿名方法，仅排序与预期不符。独立运行可用的场景，验证 17 个类型化占位、41 个明确拒绝、43 个响应模型及模拟平台、原生客户端和浏览器。不能抵消 SMOKE 失败 |
| ORDER | Rust · 已登录工作台与合成目标 | 证实不兼容 | `PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_order.py "$RC_BIN"` | F21-030 和 F21-031 在单目标与双目标各测窄屏鼠标拖动、桌面键盘。4 次请求符合主线模型，均返回 405 且无占位标记。回读各目标后恢复原序，未改偏好或唤醒历史 |
| SIM | Rust · 模拟 Windows 与 macOS 目标 | 通过 | `独立 SUPP 的 --proxies 子场景` | 检查代理命令、默认后台缺失时单次启动、Mac 独立账号与共享解决状态、受签目录、Windows 路径。没有运行 Windows 或 Mac 服务端 |
| NATIVE | Rust · Linux 隔离双客户端 | 通过 | `bash scripts/test-rust-native.sh <可信隔离二进制>` | 无外网容器内使用官方 CLI 0.180.0、共享后台和合成模型。问题重放及解决同步、审批重连与取消、发送和追加、WSS、历史明确恢复通过，检查 18 个响应模型 |
| OPENSSH | Rust · Linux 隔离 OpenSSH | 通过 | `一次性本地容器夹具，未收入仓库` | 实际 OpenSSH 密钥认证、StreamLocal 与 CLI、SFTP 和空白线程创建，检查 13 个响应模型。仅作本次补充观察，不能按仓库单独复现 |
| WIN | 双基线 · Windows 实机 | 未验证 | 无 | 没有验证 Windows 原生启动、真实 NTFS 权限、OpenSSH 代理或真实终端。9 项 Python 平台测试跳过 |
| MAC | Rust · Apple Silicon 实机 | 未验证 | 无 | 未在 Apple Silicon 上启动 RC 或实测多账号共享连接。Intel Mac 不在首期范围内 |
| EXT | 双基线 · 真实外部提供方与生产运维 | 未验证 | 无 | 未发送真实 Web Push 或 Bark，未替换生产程序、执行生产升级或操纵真实用户会话。永久删除仅用模拟数据 |

无障碍扫描保留的人工检查项为 `color-contrast`, `label-content-name-mismatch`。WebKit 运行在 Linux，未以此认定 Safari 或 macOS 实机验收通过。

## 会话排序与原版接口回归

原版 [Rust 接口检查](../../scripts/rust_stubs.py)要求匿名访问每个受保护方法返回 401。在 `PATCH /api/v2/session-order` 收到 405 后中止。[独立补测](../../scripts/feature-inventory/probe_routes.py)逐一核对全部 114 个方法，只有排序与预期不同，再单独执行可运行的子场景。整组状态仍为未通过。

[原版页面操作](../../scripts/feature-inventory/probe-order.mjs)与[服务回读](../../scripts/feature-inventory/probe_order.py)使用两条历史行。双目标情形让两行使用同一个原生会话 ID。请求都能通过主线请求模型校验，失败后按目标读取偏好恢复，没有调用历史恢复、新建或发送。

| 编号 | 操作 | Rust 隔离观察 |
| --- | --- | --- |
| [F21-030](domains/F21.psv) | 拖动手动排序 | 窄屏鼠标拖动在单目标、双目标各提交一次，均符合主线模型。Rust 返回 HTTP 405，没有占位标记。工作台按目标重读，恢复原顺序，持久偏好未变化。 |
| [F21-031](domains/F21.psv) | 键盘移动会话顺序 | 桌面键盘换位在单目标、双目标各提交一次，均符合主线模型。Rust 返回 HTTP 405，没有占位标记。工作台按目标重读，恢复原顺序，持久偏好未变化。 |

主线另有四组隔离补测，不计入主线单测声明总数。

- [排序超时与并发名额](../../scripts/feature-inventory/probe_order_timeout.py)使用原计时设置和模拟原生传输。整次排序在 20.008 秒返回 503。目标占满时，另一笔排序等待 772 毫秒收到 429，空闲目标仍可读。两次拒绝均未改动偏好，名额最终全部释放。

- [排序边界](../../scripts/feature-inventory/probe_order_limits.py)共 9 组。目标在初检时已离线、保留缓存换号、两种容量上限、临提交时账号变更或退出、安全整数耗尽均为 409。目录读取中连接异常为 503。8 组拒绝均未改变主库偏好、修订或管理器唤醒次数。另用旧数组 A、H 并按 B、A 提交，实际读回 B、H、A。未统计真实网络帧数。
- [离线升级准备](../../scripts/feature-inventory/probe_upgrade.py)核对结构 20 至 25，每种版本分有无个人库两种情形。8 组旧库成功准备为结构 25 并保持隔离，4 组边界拒绝。仅核验合成副本，未启用副本或执行正式包升级。

- [前版首页比对](../../scripts/feature-inventory/probe_predecessor.py)在私有副本使用三版工作台构建。旧包首页只多一个匹配的构建标记时校验通过。提交、两份摘要、标记或其他字节不同的 8 种对照均被拒绝。只调用打包脚本和校验函数，未安装或运行旧包。

## 原版设置面板兼容性

使用 [Chromium 交互](../../scripts/feature-inventory/probe-appearance.mjs) 和 [回读探针](../../scripts/feature-inventory/probe_appearance.py) 在合并后的 Linux 可执行文件上核验。每次只改一个设置，重开面板检查服务器结果。另用 HTTP 对照提交区分修订过期与字段拒收。仅测设置保存，未实际投递通知或操作真实会话。这组探针由盘点工具新增，不改变两棵固定 Git 树的测试注册数量及通过等级。

| 编号 | 操作 | Rust 隔离观察 |
| --- | --- | --- |
| [F16-040](domains/F16.psv) | 关闭阅读同步保护旧进度 | syncReading 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F20-036](domains/F20.psv) | 终端粘贴偏好同步 | confirmSystemPaste 对应的终端页签隐藏，未验证保存。terminalPasteEnter 对应的终端页签隐藏，未验证保存 |
| [F21-001](domains/F21.psv) | 选择浅色和深色主题 | theme 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F21-006](domains/F21.psv) | 多端修改外观的版本冲突 | 提交同一过期修订，完整设置返回 HTTP 422，仅省略两组菜单字段返回 HTTP 409，最终修订仍为 1 |
| [F21-008](domains/F21.psv) | 编辑聊天内容宽度 | chatWidth 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F21-009](domains/F21.psv) | 状态栏项目显隐 | statusFields 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F21-010](domains/F21.psv) | 状态栏项目调序 | statusFields 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F21-011](domains/F21.psv) | 完整渲染已加载的会话消息 | renderAllMessages 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F22-022](domains/F22.psv) | 全局前置和仅会话内提醒 | autoInteractionPopup 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F22-027](domains/F22.psv) | 按事件类型订阅 | notifications 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |
| [F22-028](domains/F22.psv) | 推送跟随弹窗设置 | pushFollowsPopup 单项提交通过主线模型校验，Rust 返回 HTTP 422，面板提示未确认保存，回读修订为 0 |

## 平台跳过位置

| 跳过位置 | 用例 | 关联编号 |
| --- | --- | --- |
| `tests/test_windows_platform.py:101` | `WindowsPlatformTests.test_hard_link_is_rejected` | F01-011,F01-050 |
| `tests/test_windows_platform.py:108` | `WindowsPlatformTests.test_sqlite_sidecars_inherit_private_permissions` | F01-050 |
| `tests/test_windows_platform.py:120` | `WindowsPlatformTests.test_lock_deduplicates_case_alias_and_releases_on_exit` | F01-051 |
| `tests/test_windows_platform.py:132` | `WindowsNetworkTests.test_listener_exclusive_and_partial_failure_releases_open_sockets` | F01-051 |
| `tests/test_windows_platform.py:146` | `WindowsNetworkTests.test_local_addresses_contains_ipv4_loopback` | F05-033 |
| `tests/test_windows_platform.py:34` | `WindowsPlatformTests.test_current_user_directory_and_private_file` | F01-011,F01-047,F01-049 |
| `tests/test_windows_platform.py:46` | `WindowsPlatformTests.test_host_dispatch_requires_an_ordinary_windows_token` | F01-010 |
| `tests/test_windows_platform.py:62` | `WindowsPlatformTests.test_broad_permissions_on_existing_file_are_rejected` | F01-011,F01-050 |
| `tests/test_windows_platform.py:84` | `WindowsPlatformTests.test_private_directory_rejects_broad_inheritable_permissions` | F01-050 |

## 文档、声明与实际实现

以下 36 项需结合适用版本、测试目的或运行分支解释。主线支持状态以固定版本的有效实现为准。引用默认以仓库根目录为起点。

| 类型 | 主题与编号 | 资料或测试 | 现有行为与处理 | 核对位置 |
| --- | --- | --- | --- | --- |
| 版本 | 发行标记与源码基线 F24-028,F24-030,F24-058,F24-133 | Python、工作台及 OpenAPI 版本均为 0.0.5，Rust 软件包仍为 0.0.4。主线 v0.0.5 发行说明限 Linux x86_64 | 工作台显示 Web 包版本，不能用来判断实际服务程序。分别记录后端提交、包版本和构建摘要，Rust 分支未发布 | `README.md:9`、`backend/codex_rc/__init__.py:3`、`frontend/package.json:3`、`docs/api-v2.json:7408`、`docs/releases/v0.0.5.md:3`、`rust/Cargo.toml:3`、`rust/src/main.rs:59` |
| 发行 | Windows 目标与服务端 F01-049,F24-113,F24-116 | 仓库仍有窗口、Windows 安装器及本地权限测试，主线 README 已明确停用 Windows 服务端构建 | 归入历史保留，Windows SSH 目标继续支持。Rust 原生服务的两个非 Linux 目标分别待实机验证 | `README.md:11`、`backend/codex_rc/desktop.py:50`、`packaging/windows/codex-rc.iss:1`、`docs/rust-rc-server.md:9` |
| 历史 | 内置工单和外部项目反馈 F24-001,F01-053 | 工单下线记录提到 v24，当前库版本为 25，迁移 21 仍建历史表 | 受控旧路由返回 404，历史数据保留，外部链接由用户主动打开。账号邀请及找回票据是独立能力 | `docs/support-tickets.md:9`、`docs/support-tickets.md:11`、`backend/codex_rc/server/repository.py:24`、`backend/codex_rc/server/repository.py:319`、`tests/test_web_accounts.py:698` |
| 历史 | 旧推送 API F22-006,F22-008 | 退役接口测例断言 GET、POST 和 DELETE 旧路径均返回 404 | 通知改用 notifications 及其子路径。负例只证明旧入口不存在 | `tests/test_catalog_events.py:232`、`backend/codex_rc/server/notifications.py:422`、`backend/codex_rc/server/notifications.py:426` |
| 历史 | 测试专用本机直连 F01-008,F08-004 | 测试保留本机 Unix 通道，旧本地表仍在迁移 19 中 | 测试夹具与线上服务按不同目的核销。本机仍需 SSH，不恢复直接连 Socket 的服务模式 | `tests/test_transport.py:1235`、`tests/unix_transport_fixture.py:1`、`backend/codex_rc/server/repository.py:294`、`backend/codex_rc/cli.py:242` |
| 迁移 | 初次启动与已有状态库 F01-019,F24-049,F24-050,F24-142,F24-145,F24-150 | 基础库 18、完整库 25，部分单测构造旧库或空库，Rust 建库包含相同结构 | 主线用 prepare-upgrade 从停服的 21 至 24 版库准备隔离副本，核对授权后另行激活。空库和结构 25 走各自路径，不能据表结构相同推定 Rust 能接管旧库 | `README.md:13`、`backend/codex_rc/server/repository.py:23`、`backend/codex_rc/server/repository.py:466`、`backend/codex_rc/offline_upgrade.py:34`、`rust/src/store.rs:183` |
| 数据保护 | 备份加密的范围 F24-042,F24-043 | 备份预演提示中使用加密备份称谓，备份实现分别处理 SQLite 副本和恢复密钥封装 | 密钥材料有单独保护，数据库副本按私有数据管理。不能据此推断整个 SQLite 文件已加密 | `backend/codex_rc/cli.py:101`、`backend/codex_rc/server/backup.py:254`、`backend/codex_rc/server/backup.py:245`、`backend/codex_rc/server/backup.py:284` |
| HTTP | 人工交互互斥约束 F15-043 | 公开入参没有把 choice、answers、dismiss 表达成三选一 | 运行时计算有效选项数，只接受一种。按混合输入拒绝用例验收 | `docs/api-v2.json:2367`、`backend/codex_rc/server/controls.py:832`、`tests/test_commercial_writes_interactions.py:441` |
| HTTP | 批次内重复成员 F10-029,F23-018 | OpenAPI 给出元素结构和数量上限 | 后端还检查重复线程、重复操作编号和批次编号冲突。拒绝时检查是否未占用成员 | `docs/api-v2.json:229`、`backend/codex_rc/server/controls.py:841`、`tests/test_commercial_writes_batches.py:238` |
| HTTP | 消息条件依赖 F12-003,F13-009 | 部分依赖只写入 OpenAPI 的字段说明 | 发送前按输入版本、跟随模式、空文本所需图片及附件累计大小核对。仅通过 JSON 类型不能代表可提交 | `docs/api-v2.json:2935`、`backend/codex_rc/server/controls.py:128`、`tests/test_device_commands.py:264` |
| 工作台 | 选中目录与创建时机 F11-016,F10-002 | 手册中选择现有目录和创建会话是连续动作 | 进入子目录只选候选，确认选择才回填创建界面，点击创建才发起原生创建 | `docs/user-guide.md:439`、`frontend/src/workspace/DirectoryBrowser.vue:68`、`frontend/src/WorkspaceDialog.vue:235`、`backend/codex_rc/workspaces.py:132` |
| 工作台 | 常用目录翻页提示 F11-003 | 界面可显示未完整或超出读取限制，适配器也会按下一页游标判断完整性 | 同一页游标回环也可能触发提示，不以文案反推服务端已用完真实读取预算 | `frontend/src/WorkspaceDialog.vue:147`、`frontend/src/WorkspaceDialog.vue:419`、`frontend/src/adapters/apiV2.ts:404` |
| 实时 | 目标版本兼容读取 F14-008,F14-030 | 标准快照含版本标识和目标修订，部分旧夹具省略额外字段 | 服务端正常发送完整字段，浏览器可兼容部分旧快照。能力未声明时不得据此开启恢复 | `docs/events-v2.json:639`、`docs/events-v2.json:690`、`backend/codex_rc/server/events.py:304`、`frontend/src/adapters/events.ts:188`、`frontend/tests/workspace/fixture.mjs:273` |
| 实时 | 全文和差量的互斥校验 F14-020,F14-027 | 结构契约允许正文和差量字段分别为空 | 浏览器要求 text 与 delta 恰有一个字符串，重置时不能发差量，按实际发送及拒绝分支核对 | `docs/events-v2.json:227`、`frontend/src/liveTranscript.ts:93`、`backend/codex_rc/server/live_transcript.py:123`、`backend/codex_rc/server/live_transcript.py:147` |
| 实时 | 关闭码 1008 的解释 F14-003 | 事件契约仅把该码说明为身份或来源被拒绝 | 非法二进制、长度或类型异常的客户端帧也使用 1008。不能据此单独判定登录过期 | `docs/events-v2.json:883`、`backend/codex_rc/server/events.py:388`、`backend/codex_rc/server/events.py:398` |
| 实时 | 方案正文和清单 F14-023,F17-022,F18-012 | Schema 与客户端允许 plan 活动，实际方案会以助手正文投影 | 方案正文、步骤清单和工具活动分开计数。模拟断言检验方案留在缓存而未重复出现在活动栏 | `docs/events-v2.json:175`、`frontend/src/liveTranscript.ts:157`、`backend/codex_rc/domain.py:106`、`backend/codex_rc/server/live_transcript.py:59`、`tests/test_plan_proposals.py:41` |
| 终端 | 编号和实例绑定 F20-019,F20-021 | 事件契约强调按编号接回时核对精确实例 | 空编号允许在没有实例值时新建，已有持久实例仍须匹配。关闭网页与结束实例分开 | `docs/events-v2.json:894`、`docs/events-v2.json:913`、`docs/architecture-overview.md:333`、`backend/codex_rc/server/terminal_mux.py:84` |
| 终端 | 终端槽位集合 F20-024,F20-025 | Schema 限制元素形状，字段核对测试未证明集合中编号唯一 | 前端另外拒绝重复编号。以运行时解析条件作为验收依据 | `docs/events-v2.json:954`、`frontend/src/workspace/terminalStatus.ts:36`、`tests/test_terminal_status.py:22` |
| 测试 | 预算隔离测试标题 F07-010 | Rust 测试名提及登录与 SSH | 实际断言使用普通 SSH 和自动恢复两组预算键，未覆盖 Web 登录全流程 | `rust/src/web.rs:288` |
| 测试 | 同机账号与真实 SSH F04-009,F05-029 | Rust 有两种 Mac 登录名的单元测试及模拟代理测试 | 单元测试只检查独立绑定，模拟试验补充账号和操作隔离。真实 Mac 多用户、共享连接和所有者约束另列待核实 | `rust/src/trust.rs:397`、`scripts/rust_fixture.py:790`、`docs/rust-rc-server.md:11` |
| 测试 | 同一操作跨设备去重 F12-006,F12-004 | 主线分别测试两设备同意图，Rust 夹具覆盖同一客户端重复提交 | Rust 指纹包含设备，不能用单设备重复成功证明跨设备复核语义相同 | `tests/test_device_commands.py:30`、`rust/src/operations.rs:415`、`scripts/rust_fixture.py:501` |
| 测试 | 动态展开与重复执行 F22-018,F22-020 | 通知工作线程测试由工作台套件导入，又单独通过一次 | 复验不计入新增测试总数，循环定义按 TAP 标题与静态注册点关联 | `frontend/tests/workspace/notifications.mjs:1`、`frontend/tests/notification-worker.mjs:6` |
| 测试 | 可选扩展声明 F24-105 | 检查脚本列出了 thread/fork 与 thread/compact/start 的生成声明 | 无产品调用者。协议报告将其标为仅探测，不列成主线能执行的操作 | `scripts/verify-protocol.py:213` |
| 测试 | 短测与长稳 F24-109,F24-110 | 验收工具能检查持续负载和故障恢复，本次运行有明确的五分钟时限 | 只登记本次窗口内的合成结果，长期运行和真实多端网络稳定性保留待核实 | `scripts/soak-asgi.py:1`、`scripts/soak_evidence.py:1` |
| 工作台 | 手机与桌面菜单入口 F10-009,F10-010,F10-032,F10-033,F10-037,F10-039,F21-068,F21-071 | 主线用户指南已更新。手机全屏直接列出适用操作，桌面预览前四项再展开，复制入口在全部操作中查找 | 原先固定位置说明的差异已消除。两端均按当前账号配置和可用性筛选，归档会话仍能复制 ID，不能复制终端恢复命令。大字体与真机触控仍需专项验收 | `docs/user-guide.md:69`、`docs/user-guide.md:105`、`docs/user-guide.md:107`、`frontend/src/workspace/SessionManagement.vue:85`、`frontend/src/workspace/SessionManagement.vue:149`、`frontend/src/workspace/SessionMenuFrame.vue:168` |
| HTTP | 注册了外观写入仍会拒绝新版工作台 F16-040,F21-001,F21-006,F21-008,F21-009,F21-010,F21-011,F21-084,F21-086,F21-087,F22-022,F22-027,F22-028 | OpenAPI 允许常用操作及完整排列，原版工作台即使只改主题也在同一设置对象提交两组字段。Rust 将 PUT 注册为实际处理 | 隔离 Chromium 单独更改 9 项偏好，主线模型均接受，Rust 均返回 422，修订未变。主题请求只保留任一菜单列表仍为 422，省略两项后 200。旧版本冲突只有去掉两项才得到 409。设置出错到确认前，同步阅读也可能被暂停，这一影响仅经源码核对 | `docs/api-v2.json:3829`、`docs/api-v2.json:3853`、`frontend/src/workspace/appearanceStore.ts:21`、`frontend/src/workspace/appearanceStore.ts:193`、`frontend/src/workspace/appearanceStore.ts:262`、`frontend/src/workspace/readingPositions.ts:103`、`rust/src/preferences.rs:51`、`rust/src/preferences.rs:52`、`rust/src/preferences.rs:120`、`rust/src/preferences.rs:427` |
| HTTP | 重拟开关与目标版本同时受检 F18-097,F18-101,F18-102,F18-107 | 契约的可选 replaceIfIdle 仅允许布尔真，说明限定已核验空闲时的编辑。仅检查属性类型不能保障关联字段完整 | 服务端还要求 change 为 edit、expectedRevision 有效且存在 expectedUpdatedAt，普通编辑与重拟使用不同操作指纹。提交一次目标编辑不代表原生后台一定保持空闲 | `docs/api-v2.json:2070`、`backend/codex_rc/server/controls.py:258`、`backend/codex_rc/server/controls.py:267`、`backend/codex_rc/server/operation_execution.py:337`、`backend/codex_rc/workspaces.py:425` |
| 实时 | 勿扰事件名称与实际范围 F14-014,F21-091,F21-092,F22-025 | mutes.changed 的名称保留，帧内仍只有修订和协议标识 | 单改菜单也会触发同主体回读。收到更高修订后，浏览器重新确认前只放行签名未变的提示。服务器仅在勿扰集合实际变化时使相关投递失效 | `docs/events-v2.json:889`、`backend/codex_rc/server/web.py:359`、`backend/codex_rc/server/web.py:364`、`frontend/src/workspace/appearanceStore.ts:147`、`frontend/src/workspace/sessionCatalogStore.ts:49` |
| 实时 | 队列变化与空闲判定 F18-104,F18-105,F18-106,F18-108 | 空闲核验注释提到 thread/queue/changed，当前实现没有为这个名字建立独立队列投影或请求入口 | 事件序号变化即可使原来的核验失效。队列内容仍须重新查询 thread/queue/list，不能凭没收到通知或本地没显示消息就断言空闲 | `backend/codex_rc/goal_idle.py:32`、`backend/codex_rc/goal_idle.py:51`、`backend/codex_rc/goal_idle.py:76`、`backend/codex_rc/sessions.py:434` |
| 测试 | 首个事件快照的独立目录请求 F12-031,F14-005 | 发送后不刷新目录不等于页面启动全程只能有一次目录读取 | 测试分离启动对账和消息响应，分别覆盖正常启动和启动核对重叠。以发送前基数和同步时点确认消息未引发额外目录读取，主线该提交仅改测试 | `frontend/tests/workspace/delivery.mjs:61`、`frontend/tests/workspace/delivery.mjs:207`、`frontend/tests/workspace/delivery.mjs:209` |
| 测试 | 双端合成探针与真实环境 F09-078,F18-095,F18-107,F21-093,F21-133,F24-107 | Python 合成服务与独立浏览器上下文覆盖六个场景，本次增加手机与桌面间的跨目标会话排序 | 本轮三种浏览器分别核对同一组六项。7fa96714 首轮计划同步超时的记录保留在历史报告。合成目标用量和视口不能证明真实计费或手机行为 | `scripts/probe-browser-receipts.py:111`、`scripts/probe-browser-receipts.py:126`、`scripts/probe-browser-receipts.py:164`、`scripts/probe-browser-receipts.py:197`、`frontend/tests/browser-receipts.mjs:104` |
| 契约 | 新增方法未注册与整组冒烟中止 F09-069,F21-030,F21-031,F21-117,F24-104 | 主线单目标和多目标排序统一发往 PATCH /api/v2/session-order，匿名请求应进入认证检查 | Rust 未注册该方法。匿名和四次已登录操作均返回 405，未标记占位。原版冒烟中止，分离补测不能代替通过。复用原版前端时两类移动均无法持久化 | `docs/api-v2.json:13609`、`frontend/src/adapters/apiV2.ts:142`、`backend/codex_rc/server/preferences.py:450`、`scripts/rust_stubs.py:65`、`rust/src/web.rs:278` |
| 偏好 | 旧顺序与全局序位 F09-061,F09-062,F09-076,F21-110,F21-129,F21-131 | 旧偏好可省略 manualRanks。单目标旧数组与跨账号序位并存，临时账号可在本页预览 | 空数组或缺字段不能证明能处理真实序位。检查清除筛选、重连与重新加载后隐藏位置是否保留，临时预览不得算持久同步 | `docs/api-v2.json:4254`、`backend/codex_rc/server/preferences.py:47`、`backend/codex_rc/server/session_order.py:83`、`frontend/src/domain/catalog.ts:56`、`rust/src/preferences.rs:216` |
| 升级 | 升级来源与发行版本 F24-075,F24-145,F24-147,F24-153,F24-154 | 主线正式版说明限定 GitHub 公开在线包对应公开 rc.1 的指定提交和库版本 25。公开 v0.0.4 要先离线准备副本 | 工作流固定前版不代表签名更新已在本机验证。合成旧库和本轮开发基线资源兼容测试分别核对结构与页面，均未执行真实升级 | `docs/releases/v0.0.5.md:21`、`docs/releases/v0.0.5.md:22`、`.github/workflows/linux-release.yml:16`、`backend/codex_rc/offline_upgrade.py:34`、`scripts/portable-bundle-smoke.py:285` |
| 测试 | 触摸换位与历史分页的独立性 F09-024,F09-065,F09-069,F21-030,F22-036 | 手势用例滚动列表后仍等待恰好三个标题，串行整组与一次定向重复均在第 191 行超时 | 隔离对照表明向下滚动能加载第四条历史记录，两条置顶顺序和回读仍正确。只确认此条件能复现超时，不能反推所有失败的具体时序。模拟接口 200 与 Rust 实测 405 分开 | `frontend/tests/workspace/session-selection.mjs:95`、`frontend/tests/workspace/session-selection.mjs:136`、`frontend/tests/workspace/session-selection.mjs:191`、`frontend/src/workspace/sessionPaginationStore.ts:131`、`frontend/tests/workspace/fixture.mjs:1363`、`frontend/tests/workspace/fixture.mjs:1397` |
| 升级 | 公开发行包与部署更新包的前版不同 F24-058,F24-076,F24-099,F24-154,F24-161 | 主线登记 v0.0.5 标签指向 3e168c4a。公开包以 91a7096a5f8d 为前版，7002 更新包以 b4df5dc8de3e 为前版 | 首页摘要不同先确认两次旧首页读取结果相同，再核对旧程序的提交与实际首页摘要。已打包首页只允许与前版构建提交精确匹配的唯一标记差异，不能借版本相同混用包。Rust 缺少相应元数据 | `docs/release-checklist.md:182`、`docs/release-checklist.md:185`、`docs/usr-local-deployment-handoff.md:2249`、`scripts/portable-bundle-smoke.py:274`、`scripts/portable-bundle-smoke.py:489`、`rust/src/main.rs:59` |

## 待核实场景

下列 21 组包含高风险或特定平台情形。与实现状态分开计算。[明细表](open.csv) 还列出所有尚无具名通过用例的行为，同一个编号可能既有专项限制又需补测试。

| 类别 | 场景 | 关联编号 | 缺少的证据 | 建议验收 |
| --- | --- | --- | --- | --- |
| 实机 | Windows 服务与当前用户 | F01-010,F01-011,F01-012,F01-049,F01-050,F01-051,F05-029,F08-005,F08-015,F08-016 | Linux 的代理模拟没有执行 Windows 服务端、NTFS 权限、原生 sshd 和控制通道。主线平台测试有 9 个跳过 | 在 Windows 隔离目录以启动用户运行，核验实例锁、账号身份、默认后台缺失、官方启动及登录后复用 |
| 实机 | Apple Silicon 服务与跨平台目标 | F04-009,F05-029,F05-030,F08-001,F08-017,F11-007,F15-045 | 主线无 macOS 独立登记路由，Rust 扩展只在代理夹具中验证。尚无真机权限、登录环境和多用户连接证据 | 分别验证 Mac 作为服务和目标、Linux 与 Windows 连接 Mac、同一 Web 账号多系统用户及多个 Web 账号分别认证，服务账号限制指定所有者 |
| 专项 | 登录恢复与后台启动条件 | F07-020,F07-021,F07-025,F07-039 | 现有断线测试不等同于登录恢复路径，是否允许尝试启动依赖具体策略和既有故障记录 | 用隔离代理区分登录、刷新、短时掉线、扩展重启和手动断开，逐次记录后台启动次数 |
| 专项 | 共享线程的稀有交互边界 | F15-036,F15-045,F15-069 | Linux 双客户端覆盖常用审批与问答。多字节题目标识的长度边界和过期卡片移除后的排队答案取消缺少成对断言 | 分别模拟临界多字节标识、迟到结果、并发答题和排队取消，核对原生端只能收到一次有效应答 |
| 专项 | 断线、恢复与历史重建 | F14-025,F14-031,F16-002,F16-039,F16-041 | Rust 当前缺少增量恢复协商和归档进度，拒绝用例只说明失败边界。复杂分页和长连接恢复尚未完成同条件对照 | 在可控事件源中制造代次切换、分页交错、历史中断及另端位置修改，复核状态收敛 |
| 专项 | 旧客户端修改和临时账号恢复 | F21-019,F21-027,F21-029,F22-053 | 静态比对发现临时作用域恢复、消息版本和省略静音字段存在差异。尚无两后端使用同一完整场景的对照运行 | 用旧字段集、新字段集和无版本摘要验证相同账号、同代次的读写和跨设备同步 |
| 专项 | 通知订阅与外部投递 | F22-007,F22-008,F22-015,F22-016,F22-017,F22-044 | 授权夹具主要返回通过。浏览器拒绝、工作线程未激活、空公钥与现有订阅交互，以及真实外部投递均未确认 | 先用模拟提供方和隔离浏览器检查失败顺序与订阅副作用，真实推送另行授权 |
| 专项 | 真实触屏与辅助技术 | F22-030,F22-037,F22-038,F22-054,F21-054 | 视口、触摸和键盘按浏览器模拟，颜色对比及标签等自动检查存在人工复核项 | 真机核验虚拟键盘、侧滑、底部安全区及组合输入，人工复核读屏顺序、可访问名称与对比度 |
| 专项 | 独立终端 | F20-001,F20-010,F20-012,F20-017,F20-019 | 主线用 Linux 隔离目标做过双浏览器终端检查。Rust 终端未启用，Windows 实际 PTY 和 macOS 多用户终端未验证 | 保持默认关闭，在单独授权的隔离 SSH 目标验证打开、输入、尺寸、代次、断开与多端重接 |
| 专项 | 版本切换与离线资源 | F01-033,F22-005,F24-099,F24-138 | 旧块保留通过主线跨版本夹具。错误 MIME、API 缓存排除、Rust 旧块保留和生产分块边界未逐项断言 | 在本地受控响应下校验脚本类型、跨源和私有接口拒绝缓存，比较两代构建清单 |
| 专项 | 永久删除只作合成验收 | F10-018,F10-021,F10-022,F10-024,F21-033 | 未对真实用户历史执行永久删除。依赖关系、并发引用与异步清理只有模拟和静态依据 | 继续使用合成线程模拟引用竞态、未知结果和清理失败，保留真实数据不动 |
| 专项 | 恢复对账与升级去重 | F24-052,F24-055,F24-069,F24-088,F24-123 | Linux 同机演练不证明跨系统接管，未执行真实更新。两份撤销时间谁更大及候选往返仍需独立断言 | 使用隔离副本和签名夹具检查双向时间顺序、冲突隔离、重复候选和回退点 |
| 专项 | 原生登录、账户与外部依赖 | F08-029,F08-030,F19-020,F19-021,F24-092,F24-093 | 协议和隔离模型可验证结构，未使用个人登录凭据、真实付费额度或真实外部发布服务 | 仅在具备单独授权的隔离环境核对登录和只读状态，保留版本及平台标签 |
| 长稳 | 跨网络持续运行 | F07-027,F07-030,F07-038,F14-005,F24-108,F24-109,F24-110 | 本轮 ASGI 短测约五分钟，不涵盖长期网络抖动、真实网络和驻留资源曲线 | 按独立长稳方案记录真实时长、投递缺口、内存、恢复窗口和错代率，分开标注模拟与实网 |
| 专项 | 新版完整外观与旧客户端互写 | F16-040,F20-036,F21-001,F21-006,F21-084,F21-085,F21-088,F21-091,F21-106,F22-022,F22-023,F22-053 | 原版工作台 9 项设置在 Rust 实测 422。终端页签隐藏，未试粘贴偏好。菜单与勿扰编辑、跨设备冲突及失败后的阅读进度仍需独立验证 | 后端补齐后重跑完整探针，轮流省略、清空和修改菜单字段及勿扰，再验证并发旧修订、结果不明和失败回滚 |
| 专项 | 原生目标重拟竞争与用量缺失 | F18-089,F18-093,F18-095,F18-101,F18-105,F18-106,F18-107,F18-108 | 合成目标通知和历史隔离模型不覆盖所有后台版本。真实用量缺失原因和修改后原生后台是否自行继续均不能由 RC 推断 | 隔离账号和可计数代理复查零用量、无统计、迟到通知、队列变化和附件期间竞争，分别记录 RC 请求和原生自主动作 |
| 实机 | 手机输入与返回层级 | F10-038,F10-039,F10-040,F10-041,F18-085,F20-063,F20-067,F20-069,F21-080,F21-095,F22-056,F22-058 | 合成视口不包含系统输入法、读屏及原生返回。编辑器保存时的外层右滑与合成时折叠 Alt 仍有待验证 | 在手机实机分别测试长按选字、输入法合成及键盘交替、菜单保存时标题和遮罩右滑、旋转后的状态播报和焦点 |
| 专项 | 计划同步回执偶发超时 | F18-081,F24-107 | 7fa96714 首次探针执行遇到等待超时，定向与整组复测成功。本轮三种浏览器均通过，仍未确定旧超时原因 | 后续在不同负载和网络延迟下分别记录浏览器动作、服务端回执和模拟原生调用时点，避免仅延长等待掩盖问题 |
| 专项 | 跨目标排序及隐藏顺序 | F09-074,F09-076,F09-078,F21-030,F21-031,F21-120,F21-123,F21-126,F21-128,F21-129,F21-130,F21-133 | 原版工作台在 Rust 的四种保存均为 405。主线合成验证覆盖 20 秒超时、容量、提交前账号变更和序位溢出，未统计真实 WSS 帧或验证多机离线恢复 | 补齐后端后先通过原版冒烟，再以两设备和两个隔离目标验证慢读取、冲突、整组回滚、筛选、恢复在线后序位重读与延迟已读 |
| 专项 | 正式版升级路径和回退 | F24-075,F24-133,F24-147,F24-148,F24-149,F24-150,F24-151,F24-153,F24-154,F24-160 | 12 个主线合成库组合只验证离线准备边界。未在此分支签名、安装正式包、接管旧库或在个人库复制时断电 | 以后在独立测试目录分别验收已登记前版签名更新和旧库离线预检，覆盖备份不全、恢复授权差异、复制中断、显式激活及原库回退 |
| 专项 | 触摸排序用例的列表总数依赖 | F09-024,F09-065,F09-069,F21-030,F22-036 | 完整 Chromium 工作台在排序响应为 200 后等待恰好三行超时，定向复测有波动。另测加载历史后第四行存在，置顶次序与重载正确 | 前端验收分别核对置顶行顺序和普通区分页，保留持久化、回读和请求次数检查。在真机再测长按及滚动惯性 |
