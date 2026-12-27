# 交叉核查与验证边界

对照主线 `7fa96714` 和 Rust `2b241cbf`。验证记录日期为 2026-12-27。由 [生成工具](../../scripts/feature-inventory/build.py) 输出，维护入口见 [编写约定](AUTHORING.md)。

[核查范围](coverage.md) · [批次原始登记](runs.psv) · [去敏摘要](results.json) · [测试注册位置](tests.csv) · [逐项关联](evidence.csv) · [待核实明细](open.csv)

## 证据读法

本轮环境为 Linux x86_64，Python 3.13，Node.js 22，Codex CLI 0.180.0。使用隔离测试账号、临时目录、合成模型或模拟响应，永久删除只核查合成测试。没有接管真实用户会话或操作生产服务。真实 Linux、跨平台模拟和未运行项必须分别判读。

- Python 发现 968 项，通过 959 项，9 项跳过。通过与跳过按模块、类和方法匹配。Rust 具名测试 18 项通过。
- 前端有 425 处 TAP 注册，领域等分组实际执行 194 项，工作台 365 项，共 559 项。参数化测试按标题或唯一最长固定前缀关联。工作台已导入通知工作线程用例，单独复验不再累加。另有单独运行的浏览器场景和 5 个跨端回执探针。
- 保留具名用例和参数组的对应关系。单独脚本只记录整组通过。间接导入或仅有辅助代码时按实际证据降低等级。未运行指本批没有可对应的运行记录。一次通过不能外推到同功能全部保护分支。Rust 拒绝测试通过只能证明该项拒绝行为。
- [逐项测试表](evidence.csv) 用同一编号关联多个来源。[用例登记](tests.csv)的功能编号合并了声明处的区段关联和用例内部的直接引用。用例通过只说明该测试自身的断言成立，与具体功能的关联强度另见关联限制。若无直接测试，主表明确标记。批次说明是执行摘要，不要求在生产目录运行。完整日志和运行时数据均未收入仓库。

## 验证批次

两项结果需要单独看。原版工作台更改主题在隔离 Rust 服务复现 422，详见 [请求字段对照](updates/7fa96714.md)。另一次主线计划同步探针等待设置回执 12 秒后超时，定向复测与整组重跑通过，首轮失败原因待查。下表保留三次记录，静态用例只统计一次。

| 批次 | 范围与环境 | 结果 | 命令或方法 | 观察及限制 |
| --- | --- | --- | --- | --- |
| PY | 主线 · Linux 隔离回归 | 通过并有跳过 | `python -B -W error -m unittest discover -b -s tests -v` | 发现 968 项，通过 959 项，9 项需 Windows 本地环境而跳过。按测试类和方法核对 |
| WEB | 共享前端 · Node 与浏览器夹具 | 通过 | `npm --prefix frontend run test:domain、test:session-list、test:auth-coordinator、test:auth-inventory、test:assets、test:fixture-assets、test:operations` | 6 组 TAP 共通过 194 项，另有身份调用预算 17 处、19 次调用或引用 |
| WSUI | 共享前端 · Chromium 工作台夹具 | 通过 | `npm --prefix frontend run test:workspace:domains` | 工作台 254 处注册及导入的工作线程用例，展开参数后共 365 项全部通过，未跳过或取消 |
| SW | 共享前端 · 工作线程夹具 | 通过 | `node --test frontend/tests/notification-worker.mjs` | 工作台已导入同一项，单独复验通过，不重复计数。核实设备绑定、通知显示与打开。未向真实推送服务投递 |
| BROW | 共享前端 · Chromium 浏览器夹具 | 通过 | `npm --prefix frontend run test:browser` | 共享登录、主题、反馈、退出，9 个工作台阶段及平台、旋转、键盘和移动输入场景。Windows 仅模拟目标 |
| UX | 共享前端 · Chromium 合成环境 | 通过并保留待复核项 | `npm --prefix frontend run test:auth-baseline、test:interaction-performance、test:interaction-latency、test:accessibility、test:timeline、quality:performance` | 身份、交互、长消息和本地调用预算通过。无障碍检查带有 incomplete 项，颜色对比和标签等仍需人工检验，延迟只反映本机 |
| BUILD | 主线 · 独立源码归档 | 通过 | `ruff check 和 ruff format --check 检查 backend tests scripts，前端 npm ci --offline 后执行 format:check、quality:types、build、quality:budget` | 245 个 Python 文件格式与静态检查、前端格式与严格类型、Vite 构建、静态压缩及体积预算通过。只构建 Web 资源 |
| ASSET | 主线 · Chromium 跨版本夹具 | 通过 | `node frontend/scripts/prepare-portable-release.mjs 后运行 frontend/tests/portable-upgrade.mjs` | 从 427337c0 升至 7fa96714，保留 44 个旧资源。延迟加载、Service Worker、重连、草稿与新标签确认通过 |
| SAMPLE | 共享前端 · Chromium 本机运行 | 通过 | `node frontend/tests/workspace-read-samples.mjs` | 3 组切换和增量渲染各 100 个正式样本，另各 5 个预热样本。无命令写入，仅作观测 |
| LOGIN | 主线 · Linux 和双浏览器 | 通过 | `python -B -W error scripts/test-shared-login.py --terminal` | Chromium 与 WebKit 通过 HTTPS 并发登录、重载、退出及隔离 WSS SSH PTY 回显、重开验证。WebKit 不等同于 macOS 实机 |
| RCPT1 | 主线 · 跨端探针首轮 | 未通过 | `python -B -W error scripts/probe-browser-receipts.py` | 首轮 5 项中 4 项通过。计划模式跨端同步在 planSync 等待响应 12 秒后超时，保留首次失败，原因未定 |
| RCPTRETRY | 主线 · 计划同步定向复测 | 复测通过 | `python -B -W error scripts/probe-browser-receipts.py BrowserProbe.test_plan_mode_between_mobile_and_desktop` | 只重跑首次超时的计划同步场景，1 项通过。不能据此排除偶发超时 |
| RCPT | 主线 · 隔离浏览器探针整组重跑 | 重跑通过 | `python -B -W error scripts/probe-browser-receipts.py` | 首轮和定向复测见 RCPT1、RCPTRETRY。再次执行全部 5 项均通过，覆盖会话菜单同步、目标用量与空闲重拟、计划切换、预检后另一端完成轮次、创建回执丢失。按 5 项独立声明计数 |
| APPEAR | Rust · Linux 隔离服务与 Chromium | 证实不兼容 | `PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_appearance.py "$RC_BIN"` | 9 次独立设置提交均通过主线模型校验，Rust 全部返回 422 且设置未更新。终端页签隐藏，2 项粘贴设置跳过。主题请求只保留任一菜单字段仍为 422，同时省略才返回 200。用旧修订再次核对，原版整包返回 422，去除两项返回 409，最终修订为 1 |
| EVENT | 主线 · 隔离事件探针 | 通过 | `python -B scripts/probe-event-delivery.py` | 投递缺失可检出，单目标故障后其余目标继续接收，所有者隔离及监听释放通过 |
| SSH | 主线 · Linux 原生 CLI 与隔离 SSH | 通过 | `python -B -W error scripts/verify-isolated-ssh.py` | 验证隔离的 App Server、StreamLocal 和原生 CLI 代理，只读，不创建会话或轮次 |
| REC | 主线 · Linux 同机恢复演练 | 通过 | `python -B scripts/platform-recovery-rehearsal.py，source 与 destination 分开并显式 --allow-same-host` | 10 项检查，包含私有副本、撤权、写入排斥和不重放。未实施跨系统恢复 |
| SOAK | 主线 · ASGI 模拟短测 | 通过 | `python -B scripts/soak-asgi.py --seconds 300 --fault-interval 30 --restart-every 4 --slow-target-ms 250 --result <临时文件>` | 300.009 秒，5 个用户、10 个目标、10 个模拟客户端、7 次故障、2 次运行时重启。880 次预期投递中匹配 600、合并 280，未决、超时、重复及意外投递均为零。仅覆盖五分钟模拟运行 |
| SCHEMA | 主线 · Codex CLI 0.180.0 | 通过 | `独立目录内 codex app-server generate-json-schema --experimental 后执行 python -B scripts/verify-protocol.py --schema <目录>` | 24 个 RPC 方法、4 个服务端请求、13 种通知和 21 组字段契约通过。仅核查生成声明 |
| API | 双基线 · 契约与生成物 | 通过 | `python -B scripts/check-api-compat.py、python -B scripts/export-rust-schema.py --check，临时导出 OpenAPI、WSS 和前端类型` | HTTP v2 兼容检查、Rust SQL 对照通过。主线 3 份生成物再生成后字节一致，声明未涵盖的约束仍按运行代码核对 |
| RS | Rust · Linux x86_64 | 通过 | `cargo fmt --manifest-path rust/Cargo.toml --check 及 cargo test --manifest-path rust/Cargo.toml --locked --offline` | 18 个 Rust 测试通过。按模块和函数对应，不将模拟路径判为跨系统实机通过 |
| SMOKE | Rust · Linux 二进制、模拟 SSH 与 Chromium | 通过 | `python -B scripts/test-rust-server.py <可信隔离二进制> --browser --native --proxies` | 113 个主线方法可路由，17 个类型化占位、41 个明确拒绝、15 个声明部分实现。检查 43 个 v2 响应模型，含 Mac 扩展。通过工作台、人机交互、SFTP 和授权边界场景 |
| SIM | Rust · 模拟 Windows 与 macOS 目标 | 通过 | `同一次 SMOKE 的 --proxies 子场景` | 检查代理命令、默认后台缺失时单次启动、Mac 独立账号与共享解决状态、受签目录、Windows 路径。没有运行 Windows 或 Mac 服务端 |
| NATIVE | Rust · Linux 隔离双客户端 | 通过 | `bash scripts/test-rust-native.sh <可信隔离二进制>` | 无外网容器内使用官方 CLI 0.180.0、共享后台和合成模型。问题重放及解决同步、审批重连与取消、发送和追加、WSS、历史明确恢复通过，检查 18 个响应模型 |
| OPENSSH | Rust · Linux 隔离 OpenSSH | 通过 | `一次性本地容器夹具，未收入仓库` | 实际 OpenSSH 密钥认证、StreamLocal 与 CLI、SFTP 和空白线程创建，检查 13 个响应模型。仅作本次补充观察，不能按仓库单独复现 |
| WIN | 双基线 · Windows 实机 | 未验证 | 无 | 没有验证 Windows 原生启动、真实 NTFS 权限、OpenSSH 代理或真实终端。9 项 Python 平台测试跳过 |
| MAC | Rust · Apple Silicon 实机 | 未验证 | 无 | 未在 Apple Silicon 上启动 RC 或实测多账号共享连接。Intel Mac 不在首期范围内 |
| EXT | 双基线 · 真实外部提供方与生产运维 | 未验证 | 无 | 未发送真实 Web Push 或 Bark，未替换生产程序、执行生产升级或操纵真实用户会话。永久删除仅用模拟数据 |

无障碍扫描保留的人工检查项为 `color-contrast`, `label-content-name-mismatch`。WebKit 运行在 Linux，未以此认定 Safari 或 macOS 实机验收通过。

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

以下 31 项需结合适用版本、测试目的或运行分支解释。主线支持状态以固定版本的有效实现为准。引用默认以仓库根目录为起点。

| 类型 | 主题与编号 | 资料或测试 | 现有行为与处理 | 核对位置 |
| --- | --- | --- | --- | --- |
| 版本 | 发行标记与源码基线 F24-030,F24-058 | 主线自述为 0.0.5-rc.1，Rust 软件包仍为 0.0.4，Web 源码相同 | 单独列两个提交和包内版本，以源码及各自构建为对照依据 | `README.md:9`、`backend/codex_rc/__init__.py:3`、`rust/Cargo.toml:3`、`rust/src/main.rs:56` |
| 发行 | Windows 目标与服务端 F01-049,F24-113,F24-116 | 仓库仍有窗口、Windows 安装器及本地权限测试，主线 README 已明确停用 Windows 服务端构建 | 归入历史保留，Windows SSH 目标继续支持。Rust 原生服务的两个非 Linux 目标分别待实机验证 | `README.md:11`、`backend/codex_rc/desktop.py:50`、`packaging/windows/codex-rc.iss:1`、`docs/rust-rc-server.md:9` |
| 历史 | 内置工单和外部项目反馈 F24-001,F01-053 | 工单下线记录提到 v24，当前库版本为 25，迁移 21 仍建历史表 | 受控旧路由返回 404，历史数据保留，外部链接由用户主动打开。账号邀请及找回票据是独立能力 | `docs/support-tickets.md:9`、`docs/support-tickets.md:11`、`backend/codex_rc/server/repository.py:24`、`backend/codex_rc/server/repository.py:319`、`tests/test_web_accounts.py:698` |
| 历史 | 旧推送 API F22-006,F22-008 | 退役接口测例断言 GET、POST 和 DELETE 旧路径均返回 404 | 通知改用 notifications 及其子路径。负例只证明旧入口不存在 | `tests/test_catalog_events.py:232`、`backend/codex_rc/server/notifications.py:422`、`backend/codex_rc/server/notifications.py:426` |
| 历史 | 测试专用本机直连 F01-008,F08-004 | 测试保留本机 Unix 通道，旧本地表仍在迁移 19 中 | 测试夹具与线上服务按不同目的核销。本机仍需 SSH，不恢复直接连 Socket 的服务模式 | `tests/test_transport.py:1235`、`tests/unix_transport_fixture.py:1`、`backend/codex_rc/server/repository.py:294`、`backend/codex_rc/cli.py:228` |
| 迁移 | 初次启动与已有状态库 F01-019,F24-049,F24-050 | 基础库 18、完整库 25，部分单测构造旧库或空库，Rust 建库包含相同结构 | 只认可显式受控的离线升级与空库条件。结构相同没有证明 Rust 可以接管 Python 现有状态 | `README.md:13`、`backend/codex_rc/server/repository.py:23`、`backend/codex_rc/server/repository.py:466`、`backend/codex_rc/server/backup.py:191`、`rust/src/store.rs:183` |
| 数据保护 | 备份加密的范围 F24-042,F24-043 | 备份预演提示中使用加密备份称谓，备份实现分别处理 SQLite 副本和恢复密钥封装 | 密钥材料有单独保护，数据库副本按私有数据管理。不能据此推断整个 SQLite 文件已加密 | `backend/codex_rc/cli.py:101`、`backend/codex_rc/server/backup.py:238`、`backend/codex_rc/server/backup.py:258`、`backend/codex_rc/server/backup.py:278` |
| HTTP | 人工交互互斥约束 F15-043 | 公开入参没有把 choice、answers、dismiss 表达成三选一 | 运行时计算有效选项数，只接受一种。按混合输入拒绝用例验收 | `docs/api-v2.json:2367`、`backend/codex_rc/server/controls.py:832`、`tests/test_commercial_writes_interactions.py:441` |
| HTTP | 批次内重复成员 F10-029,F23-018 | OpenAPI 给出元素结构和数量上限 | 后端还检查重复线程、重复操作编号和批次编号冲突。拒绝时检查是否未占用成员 | `docs/api-v2.json:229`、`backend/codex_rc/server/controls.py:841`、`tests/test_commercial_writes_batches.py:238` |
| HTTP | 消息条件依赖 F12-003,F13-009 | 部分依赖只写入 OpenAPI 的字段说明 | 发送前按输入版本、跟随模式、空文本所需图片及附件累计大小核对。仅通过 JSON 类型不能代表可提交 | `docs/api-v2.json:2935`、`backend/codex_rc/server/controls.py:128`、`tests/test_device_commands.py:264` |
| 工作台 | 选中目录与创建时机 F11-016,F10-002 | 手册中选择现有目录和创建会话是连续动作 | 进入子目录只选候选，确认选择才回填创建界面，点击创建才发起原生创建 | `docs/user-guide.md:422`、`frontend/src/workspace/DirectoryBrowser.vue:68`、`frontend/src/WorkspaceDialog.vue:235`、`backend/codex_rc/workspaces.py:132` |
| 工作台 | 常用目录翻页提示 F11-003 | 界面可显示未完整或超出读取限制，适配器也会按下一页游标判断完整性 | 同一页游标回环也可能触发提示，不以文案反推服务端已用完真实读取预算 | `frontend/src/WorkspaceDialog.vue:147`、`frontend/src/WorkspaceDialog.vue:419`、`frontend/src/adapters/apiV2.ts:384` |
| 实时 | 目标版本兼容读取 F14-008,F14-030 | 标准快照含版本标识和目标修订，部分旧夹具省略额外字段 | 服务端正常发送完整字段，浏览器可兼容部分旧快照。能力未声明时不得据此开启恢复 | `docs/events-v2.json:639`、`docs/events-v2.json:690`、`backend/codex_rc/server/events.py:304`、`frontend/src/adapters/events.ts:188`、`frontend/tests/workspace/fixture.mjs:209` |
| 实时 | 全文和差量的互斥校验 F14-020,F14-027 | 结构契约允许正文和差量字段分别为空 | 浏览器要求 text 与 delta 恰有一个字符串，重置时不能发差量，按实际发送及拒绝分支核对 | `docs/events-v2.json:227`、`frontend/src/liveTranscript.ts:93`、`backend/codex_rc/server/live_transcript.py:123`、`backend/codex_rc/server/live_transcript.py:147` |
| 实时 | 关闭码 1008 的解释 F14-003 | 事件契约仅把该码说明为身份或来源被拒绝 | 非法二进制、长度或类型异常的客户端帧也使用 1008。不能据此单独判定登录过期 | `docs/events-v2.json:883`、`backend/codex_rc/server/events.py:388`、`backend/codex_rc/server/events.py:398` |
| 实时 | 方案正文和清单 F14-023,F17-022,F18-012 | Schema 与客户端允许 plan 活动，实际方案会以助手正文投影 | 方案正文、步骤清单和工具活动分开计数。模拟断言检验方案留在缓存而未重复出现在活动栏 | `docs/events-v2.json:175`、`frontend/src/liveTranscript.ts:157`、`backend/codex_rc/domain.py:106`、`backend/codex_rc/server/live_transcript.py:59`、`tests/test_plan_proposals.py:41` |
| 终端 | 编号和实例绑定 F20-019,F20-021 | 事件契约强调按编号接回时核对精确实例 | 空编号允许在没有实例值时新建，已有持久实例仍须匹配。关闭网页与结束实例分开 | `docs/events-v2.json:894`、`docs/events-v2.json:913`、`docs/architecture-overview.md:325`、`backend/codex_rc/server/terminal_mux.py:84` |
| 终端 | 终端槽位集合 F20-024,F20-025 | Schema 限制元素形状，字段核对测试未证明集合中编号唯一 | 前端另外拒绝重复编号。以运行时解析条件作为验收依据 | `docs/events-v2.json:954`、`frontend/src/workspace/terminalStatus.ts:36`、`tests/test_terminal_status.py:22` |
| 测试 | 预算隔离测试标题 F07-010 | Rust 测试名提及登录与 SSH | 实际断言使用普通 SSH 和自动恢复两组预算键，未覆盖 Web 登录全流程 | `rust/src/web.rs:288` |
| 测试 | 同机账号与真实 SSH F04-009,F05-029 | Rust 有两种 Mac 登录名的单元测试及模拟代理测试 | 单元测试只检查独立绑定，模拟试验补充账号和操作隔离。真实 Mac 多用户、共享连接和所有者约束另列待核实 | `rust/src/trust.rs:397`、`scripts/rust_fixture.py:790`、`docs/rust-rc-server.md:11` |
| 测试 | 同一操作跨设备去重 F12-006,F12-004 | 主线分别测试两设备同意图，Rust 夹具覆盖同一客户端重复提交 | Rust 指纹包含设备，不能用单设备重复成功证明跨设备复核语义相同 | `tests/test_device_commands.py:30`、`rust/src/operations.rs:415`、`scripts/rust_fixture.py:501` |
| 测试 | 动态展开与重复执行 F22-018,F22-020 | 通知工作线程测试由工作台套件导入，又单独通过一次 | 复验不计入新增测试总数，循环定义按 TAP 标题与静态注册点关联 | `frontend/tests/workspace/notifications.mjs:1`、`frontend/tests/notification-worker.mjs:6` |
| 测试 | 可选扩展声明 F24-105 | 检查脚本列出了 thread/fork 与 thread/compact/start 的生成声明 | 无产品调用者。协议报告将其标为仅探测，不列成主线能执行的操作 | `scripts/verify-protocol.py:213` |
| 测试 | 短测与长稳 F24-109,F24-110 | 验收工具能检查持续负载和故障恢复，本次运行有明确的五分钟时限 | 只登记本次窗口内的合成结果，长期运行和真实多端网络稳定性保留待核实 | `scripts/soak-asgi.py:1`、`scripts/soak_evidence.py:1` |
| 工作台 | 旧菜单位置说明与可配置入口 F10-009,F10-010,F10-032,F10-033,F21-068,F21-071 | 用户指南列表段落仍用固定的两行入口、左上角复制和手机居中定位描述菜单 | 同文自定义菜单段落和当前组件允许调整两区，全部操作预览按可用项取前四个，手机靠近下沿并避开安全区。复制资格按归档状态判断，不能依赖固定坐标 | `docs/user-guide.md:69`、`docs/user-guide.md:104`、`docs/user-guide.md:106`、`frontend/src/workspace/SessionManagement.vue:85`、`frontend/src/workspace/SessionManagement.vue:149`、`frontend/src/workspace/SessionMenuFrame.vue:169` |
| HTTP | 注册了外观写入仍会拒绝新版工作台 F16-040,F21-001,F21-006,F21-008,F21-009,F21-010,F21-011,F21-084,F21-086,F21-087,F22-022,F22-027,F22-028 | OpenAPI 允许常用操作及完整排列，原版工作台即使只改主题也在同一设置对象提交两组字段。Rust 将 PUT 注册为实际处理 | 隔离 Chromium 单独更改 9 项偏好，主线模型均接受，Rust 均返回 422，修订未变。主题请求只保留任一菜单列表仍为 422，省略两项后 200。旧版本冲突只有去掉两项才得到 409。设置出错到确认前，同步阅读也可能被暂停，这一影响仅经源码核对 | `docs/api-v2.json:3829`、`docs/api-v2.json:3853`、`frontend/src/workspace/appearanceStore.ts:21`、`frontend/src/workspace/appearanceStore.ts:193`、`frontend/src/workspace/appearanceStore.ts:262`、`frontend/src/workspace/readingPositions.ts:103`、`rust/src/preferences.rs:51`、`rust/src/preferences.rs:52`、`rust/src/preferences.rs:120`、`rust/src/preferences.rs:427` |
| HTTP | 重拟开关与目标版本同时受检 F18-097,F18-101,F18-102,F18-107 | 契约的可选 replaceIfIdle 仅允许布尔真，说明限定已核验空闲时的编辑。仅检查属性类型不能保障关联字段完整 | 服务端还要求 change 为 edit、expectedRevision 有效且存在 expectedUpdatedAt，普通编辑与重拟使用不同操作指纹。提交一次目标编辑不代表原生后台一定保持空闲 | `docs/api-v2.json:2070`、`backend/codex_rc/server/controls.py:258`、`backend/codex_rc/server/controls.py:267`、`backend/codex_rc/server/operation_execution.py:337`、`backend/codex_rc/workspaces.py:425` |
| 实时 | 勿扰事件名称与实际范围 F14-014,F21-091,F21-092,F22-025 | mutes.changed 的名称保留，帧内仍只有修订和协议标识 | 单改菜单也会触发同主体回读。收到更高修订后，浏览器重新确认前只放行签名未变的提示。服务器仅在勿扰集合实际变化时使相关投递失效 | `docs/events-v2.json:889`、`backend/codex_rc/server/web.py:359`、`backend/codex_rc/server/web.py:364`、`frontend/src/workspace/appearanceStore.ts:147`、`frontend/src/workspace/sessionCatalogStore.ts:49` |
| 实时 | 队列变化与空闲判定 F18-104,F18-105,F18-106,F18-108 | 空闲核验注释提到 thread/queue/changed，当前实现没有为这个名字建立独立队列投影或请求入口 | 事件序号变化即可使原来的核验失效。队列内容仍须重新查询 thread/queue/list，不能凭没收到通知或本地没显示消息就断言空闲 | `backend/codex_rc/goal_idle.py:32`、`backend/codex_rc/goal_idle.py:51`、`backend/codex_rc/goal_idle.py:76`、`backend/codex_rc/sessions.py:434` |
| 测试 | 首个事件快照的独立目录请求 F12-031,F14-005 | 发送后不刷新目录不等于页面启动全程只能有一次目录读取 | 测试分离启动对账和消息响应，分别覆盖正常启动和启动核对重叠。以发送前基数和同步时点确认消息未引发额外目录读取，主线该提交仅改测试 | `frontend/tests/workspace/delivery.mjs:61`、`frontend/tests/workspace/delivery.mjs:207`、`frontend/tests/workspace/delivery.mjs:209` |
| 测试 | 双端合成探针与真实环境 F18-095,F18-107,F21-093,F24-107 | 新增跨设备菜单及目标用量和重拟验证，五项探针由隔离服务、模拟原生后台和独立浏览器运行 | 本次旧有 Plan 同步用例首轮等候设置超时，单项和整组重跑通过。保留失败记录，不推定超时原因，也不将合成用量变化等同真实计费或手机验证 | `scripts/probe-browser-receipts.py:110`、`scripts/probe-browser-receipts.py:125`、`scripts/probe-browser-receipts.py:158`、`frontend/tests/browser-receipts.mjs:138` |

## 待核实场景

下列 18 组包含高风险或特定平台情形。与实现状态分开计算。[明细表](open.csv) 还列出所有尚无具名通过用例的行为，同一个编号可能既有专项限制又需补测试。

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
| 实机 | 手机输入与返回层级 | F18-085,F20-063,F20-067,F20-069,F20-073,F21-080,F21-095,F22-056,F22-058 | 合成视口不包含系统输入法、读屏及原生返回。编辑器保存时的外层右滑与合成时折叠 Alt 仍有待验证 | 在手机实机分别测试长按选字、输入法合成及键盘交替、菜单保存时标题和遮罩右滑、旋转后的状态播报和焦点 |
| 专项 | 计划同步回执偶发超时 | F18-081,F24-107 | 本轮五项探针首次执行时计划同步等待超时，定向与整组复测均成功，尚未确定首轮原因 | 后续在不同负载和网络延迟下分别记录浏览器动作、服务端回执和模拟原生调用时点，避免仅延长等待掩盖问题 |
