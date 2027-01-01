# Codex RC 候选发布验收清单

公开下载以 [GitHub Releases](https://github.com/wanguo99/codex-rc/releases) 中通过工作流的对应提交为准。初次发行及撤下记录保留在下文，旧双模式候选的证据见 [Git 历史](https://github.com/wanguo99/codex-rc/blob/3de0629/docs/release-checklist.md)。

## 代码及功能验收

- 验证 Linux 单文件首次交互初始化、已有实例使用原目录启动和源码 `init-admin -c <配置文件> --data-dir <私有目录>`。启动与维护命令应拒绝旧模式参数，不允许选择其他状态库。核对[旧配置校验规则](deployment-reference.md#toml-启动配置)。
- 工作台 `/`、登录页 `/login`、允许公开注册时的 `/?register=1` 与旧书签 `/central/` 均应可用。核对 v2 部署响应仅含 `apiVersion`（值为 `2`）、`messageLimits`、`sshTerminal`，健康和诊断响应不含 `mode`。确认旧 v1、本机 Unix Socket 直连及原生队列接口已关闭。
- 会话目录、聊天、消息、模型与权限、人工交互、图片、排序、偏好、账号与设备保留跨目标和跨账号隔离。确认普通用户可访问反馈链接，无权管理更新。诊断复制不向外发送数据。
- 永久删除仅合成或模拟；不得自动审批、重复提交未知操作或改变原生后台。
- 隔离安装、备份恢复、撤权、未知操作保护、版本回退。
- 三浏览器合成回归、类型和构建检查、依赖/安全复核。

代码及模拟验证的实测记录见 [维护重构计划](maintenance-refactor-plan.md)。

## Linux 单文件发行候选

在干净的完整检出中按[容器构建说明](shared-release.md#container-builder)核对工具来源、选择前序并运行 `./devtool build package -b config-origin-backend-origin-frontend`。对照本轮 `candidate.json` 与 `release-bin/evidence.json` 中的提交、前序、资源和程序摘要，核对归档摘要。GitHub 工作流在构建前独立校验 Devtool 的固定摘要和版本，Ubuntu 24.04 复验作业在执行下载的程序前，核对前序程序的独立作业输出摘要、候选证据及两份复核清单。内部报告只随 `linux-native-build` 交接，公开归档仍为六个成员。

2026-12-20 手动候选 [#50510236969](https://github.com/wanguo99/codex-rc/actions/runs/50510236969) 在 `40b7ec60dc77dff7a686ed6d855a2bb593885ceb` 成功。Ubuntu 22.04 构建和 Ubuntu 24.04 归档复验通过，含公开源码核对、升级回退、解包比对及启动。另从 GitHub 匿名下载该提交源码核对 537 个文件通过。publish 按设计跳过，未创建发行。

登录 GitHub 后可在保留期内下载[候选包](https://github.com/wanguo99/codex-rc/actions/runs/50510236969/artifacts/17318454782)和[内部构建与复核材料](https://github.com/wanguo99/codex-rc/actions/runs/50510236969/artifacts/17319077252)。GitHub 报告的候选制品外层 ZIP SHA-256 为 `ca221287fd45daacac6145cdcf3460e0f3aaa2ed4e1934d68e78c1f025f54a8e`。匿名下载制品返回 HTTP 401，云端包内校验依据工作流结果，未在本机独立下载复算。解压 ZIP 后使用附带的 SHA256SUMS 核对 tar.gz。

本地样包 `9e9e058` 已复核内外校验和、包内 GPL 全文、提交链接和 evidence 文件。组件清单及声明清单的 SHA-256 均与解包后的可执行文件一致。130 个条目引用 88 份不同的声明原文，逐份重新计算摘要通过，输入范围内未缺文本。59 个字体文件均匹配本地 KaTeX 发行文件。该样包与下次正式发行应分别核验。

2026-12-19 手动候选 [#50505136699](https://github.com/wanguo99/codex-rc/actions/runs/50505136699) 在 `78c941c` 通过容器构建、Ubuntu 24.04 升级回退及解包实测。仅上传内部制品，未签名或发布。该次运行早于公开源码校验和两份清单的引入。

`./devtool build package` 另生成内部复核材料 `notice-review.json`，含构建虚拟环境、CPython、指定 Ubuntu 包及两版前端非开发依赖中的声明。以 `packageSha256` 对齐组件清单，在 `components` 按组件查找原文摘要，在 `textsBySha256` 取原文。先核对 `missingTexts`，再对照成品补查内联、静态链接和未识别组件。构建工具可能未进入成品。此材料不能直接用作最终对外 NOTICE。

在 `78c941c` 与前序 `5e51d8f` 的隔离容器复核中，130 个复核条目对应 88 份不同文本。http_ece 1.2.1 的安装包未包含许可文本。仅在该版本模块与[上游固定提交](https://github.com/martinthomson/encrypted-content-encoding/tree/676b0096206abc8b7689ea714c920a3c9a1d32dc/python/http_ece)字节摘要一致时，采用[上游许可原文](https://github.com/martinthomson/encrypted-content-encoding/blob/676b0096206abc8b7689ea714c920a3c9a1d32dc/LICENSE)的[仓库副本](../packaging/notices/http_ece-1.2.1.LICENSE)。实际发行时仍需复核对应源码和第三方声明的交付。

选定配置后，本地 `./devtool build package` 和 `./devtool build update` 生成的 `component-inventory.json` 位于 `dist/` 同级，在 CI 中随内部制品 `linux-native-build` 留存。用 [清单脚本](../scripts/inventory-linux-candidate.py) 读取可信构建的单文件前先核对 evidence 中的大小和 SHA-256。清单列出 PYZ 模块、PyInstaller 二进制条目、字体、声明及前端脚本样式，对后四组记录解包字节摘要，并核对 Pele/Lucide 声明与仓库原件相同。公开升级包仍保留六个成员。

在本地 `78c941c` 样本上识别到 1,257 个 PYZ 模块、103 个二进制条目、59 个字体文件、9 个声明文件和 65 个 JS/CSS 文件。条目数不是独立依赖数。复核时需对照本版和前序保留资源，核对 Python 运行时、SQLite、OpenSSL、Pillow 随包库、KaTeX 字体及打包进脚本的第三方代码。内联、静态链接和改名组件可能不在声明分组，清单不替代 NOTICE 或独立许可审查。

归档作业从包内说明对应的公开 GitHub 地址匿名下载源码，使用 [源码核对脚本](../scripts/check-release-source.py) 对比候选 Git 树，拒绝内容或可执行标记不同、缺失或重复的文件。正式发布说明附上对应提交的下载链接。2026-12-19 在本机核对 `78c941c` 公开源码共 530 个文件通过，含构建和安装脚本。该检查不覆盖第三方依赖对应源码，正式发布仍须核对冻结候选。

签名更新上线前，在受保护的发行流程配置专用 Ed25519 私钥 Secret `CODEX_RC_UPDATE_KEY`（完整 PEM），核对导出的公钥与 scripts/github-release.pub 一致，确保工作流、标签和 Secret 访问权限受保护。限制标签和工作流修改权限。按[工作流](../.github/workflows/linux-release.yml)逐项核对标签对应的历史提交。无固定映射时，先将仓库变量 `CODEX_RC_PREVIOUS_COMMIT` 设为本次前序的完整提交 SHA。推送新标签时缺少该值、格式不符或指向当前提交，工作流在打包前停止。只有手动演练在缺少映射和变量时才回退到 `7be4d14fe02e481562cd72bd9f836e92c7154103`，这是 [v0.0.3 维护升级的前序](releases/v0.0.3.md)，状态库为 v24。公开 `v0.0.3-rc` 对应 `5e51d8f64febbc722d61fa7ffccfeadee33b1061`，状态库为 v22。核对上一版资源及目标 schema。标签发布缺密钥会失败，手动候选不读取密钥。发布后独立核对归档、SHA256SUMS、同名前缀的 .json 和 .json.sig，验证签名、内嵌版本及切换回退。详见[托管更新](shared-release.md#通过-github-更新托管服务)。

独立的 [Linux release candidate](../.github/workflows/linux-release.yml) 手动出包流程以 Ubuntu 22.04 x64 构建并在 Ubuntu 24.04 复验，使用声明的前序构建做升级和回退。归档必须通过内外校验、从 tar.gz 解包后执行、`-c` 启动、`--check`、HTTPS/WSS、首次改密与重启。只有成功运行的候选才可供用户下载；不把历史跨平台成功当成当前提交的验收，不自动创建稳定发布或切换现有源码部署。安装见[指南](getting-started.md#单文件候选)。

2026-12-10 本地候选 `df54081d9015` 在 Debian 13 x86_64（glibc 2.41）生成 41,463,510 字节归档，包内 SQLite 3.54.1；内外 SHA-256、成员权限、真实 ELF、交互首启及重启、配置指定与校验、HTTPS/WSS、声明前序升级回退及 Chromium 旧标签页通过。归档 SHA-256 为 `e69adf386cee570ccb77dedaaaa94467abdacce96788a7dc480e6fb929443c20`。本地包不宣称 Ubuntu 22.04 兼容；新 Linux 工作流的两平台实际验收以成功运行记录为准。

带 `-rc` 或 `-rc.N` 的版本标签沿用同一构建、归档和验证过程。GitHub 将它们标记为预发布，并保留现有 Latest。两端版本号和对应的 `docs/releases/<标签>.md` 必须与标签一致。`v0.0.3-rc` 的升级和回退基线是 `v0.0.2` 的提交 `ac1f9f0c3aa3`。

## 0.0.1 Linux 发行（2026-12-10，历史记录，已撤下）

所有者明确授权首个 GitHub Release 和清理旧标签。本地与 GitHub 的五个旧标签已删除，当时标签 `v0.0.1` 固定为 `02d29c341fbf`，不改变历史提交。首次发布工作流在 Ubuntu 22.04 发现系统 SQLite 不支持 `unixepoch()`，未创建发行；切换测试使用同一经固定摘要验证的 SQLite 3.54.1 后重试通过。最终 [Linux release #48464718467](https://github.com/wanguo99/codex-rc/actions/runs/48464718467) 的 build、archive、publish 均成功，Ubuntu 22.04 原生打包与全量 304 项回归、Ubuntu 24.04 独立升级回退、解包校验、HTTPS/WSS、首次改密与备份通过。当时公开的 `v0.0.1` 含 `codex-rc-linux-amd64.tar.gz`（53,029,543 字节）和 `SHA256SUMS`，下载清单与 GitHub 资产摘要均为 `ae4b44aaf9ec0b35a2207ab8e111f29b9952152386808ac222b6f8e784fe4435`。无 Windows 发行资产。

常规 [CI #48464673888](https://github.com/wanguo99/codex-rc/actions/runs/48464673888) 的 `test:auth-baseline` 审批卡片关闭后立即断言后台写入的用例失败，本地同样复现。该断言与现行后台异步提交存在时序差异，仍需独立复核；不把独立出包工作流通过等同于全部 CI 或稳定性验收通过。线上 7002 保持原已运行构建，发行号和公开包不触发部署重启。 后续主线 `62a27fe622d2` 将该基准调整为分别测量卡片关闭和后台响应，Chromium 基准已通过，同一公开发行标签及资产不变。

### 暂停公开发行

2026-12-10 首次发行后，按当时所有者要求暂停。一次性维护作业删除了该 Release 和下载资产，随后删除对应本地及 GitHub 标签与临时维护分支。清理完成时 GitHub 发行列表及版本标签均为空，保留源码提交、历史验证及现有 7002 服务。

## 0.0.1 Linux 重新发行（2026-12-10）

按所有者授权重新发布开发版本 `v0.0.1`，标签指向 `50e6f801082e7e08909202a63534bb450aef9a03`。主线 CI 通过，发行工作流的构建、归档与发布均通过。Ubuntu 22.04 完成原生构建和回归，Ubuntu 24.04 完成解包启动、升级与回退、HTTPS/WSS、首次改密与重启验证。 [主线 CI #48498594981](https://github.com/wanguo99/codex-rc/actions/runs/48498594981) · [发行工作流 #48498608191](https://github.com/wanguo99/codex-rc/actions/runs/48498608191)

GitHub 于北京时间 15:54 发布 Linux x86_64 归档和 `SHA256SUMS`。从公开链接重新下载两项资产，核对了 GitHub 资产摘要、归档和包内文件的 SHA-256，并确认包内构建证据记录了对应提交和 SQLite 3.54.1。归档为 53,049,576 字节，SHA-256 为 `5db74be846385f2fbaac990ff96c8c0a36abe673c0451a7872777e541a96433f`。 [GitHub Release](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.1)

## 复现命令

`db33abcca7e3` 复现的事件探针、短测与 WebKit 上传失败已完成[隔离复测](commercial-p0-verification.md)。P0 记录不包含正式候选冻结、真机复核或完整长稳。

当前完整服务使用 schema 25。从 schema 21 至 24 升级时，须在独立目录[验证备份并显式升级副本](central-m7-operations.md#offline-schema-23)。保留旧程序及对应数据库，核对撤权记录和未决操作后再决定是否切换。

```bash
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/ruff check backend tests scripts
.venv/bin/ruff format --check backend tests scripts
npm --prefix frontend run test:domain
npm --prefix frontend run test:session-list
npm --prefix frontend run test:auth-coordinator
npm --prefix frontend run test:auth-inventory
npm --prefix frontend run test:assets
npm --prefix frontend run format:check
npm --prefix frontend run build
npm --prefix frontend run quality:budget
npm --prefix frontend run test:workspace:domains
npm --prefix frontend run test:accessibility
npm --prefix frontend run test:browser
PLAYWRIGHT_BROWSER=firefox npm --prefix frontend run test:browser
PLAYWRIGHT_BROWSER=webkit npm --prefix frontend run test:browser
PYTHONPATH=backend .venv/bin/python -B scripts/export-openapi.py
npm --prefix frontend run api:generate
.venv/bin/python scripts/check-api-compat.py
```

隔离合成负载不连接真实 Codex、SSH、FRP 或公网：

```bash
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 90 --fault-interval 30 --restart-every 1 --result .local/asgi-smoke.json
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 86400 --result .local/asgi-24h.json
PYTHONPATH=backend .venv/bin/python -B scripts/soak-asgi.py --seconds 259200 --after-baseline .local/asgi-24h.json --result .local/asgi-72h.json
```

重启故障为独立 ASGI 应用重建：不重用已关闭的连接运行时，同一合成数据库、签名密钥及客户端凭据，事件流在重启后重新连接。短测必须出现至少一次目标断线和一次运行时重启且无错误。正式 72 小时测试只在完整 24 小时基准通过后开始，固定同一候选源码。

本地无障碍自动扫描覆盖登录、桌面列表、桌面聊天及 390px 移动视口聊天；报告未自动判断的颜色与名称项仍需要人工核对。命令和限制见[测试指南](testing.md)。

## 历史候选状态（2026-12-07）

固定候选 `22836b4cfbb9` 的本地综合验收已通过：240 项后端、三浏览器完整与独立域、自动无障碍视口、离线干净构建、依赖扫描、隔离安装回退、真实安装 CLI 的隔离 SSH 只读专项及合成短时重启。7002 后续布局、状态显示、连接管理及浏览器主题同步优化、侧栏三档主题选择及 统一主题、首屏预加载与移动端真实边缘静态版 `9c94cb8629c0` 已经独立构建及三引擎相关回归并上线，后端保持 `a2d0c27eb954`；三入口线上验证通过。长稳仍固定 `22836b4cfbb9` 的同后端源码，不将其结果冒充新界面的完整候选验收。候选独立基准已启动，24h/72h 均未完成；旧版本测试证据不替代现候选。实际生产回退只做隔离演练与保留检查点，不切换生产来验证回退。其余真实专项仍待验收，详见[实施记录](maintenance-refactor-plan.md)。

## 历史开发候选（2026-12-08）

模块解耦 R7b 固定运行源码 `d462356343f4`，7002 后端构建 `2e44f31c5d1f`、静态前端构建 `d462356343f4`。258 项后端、三引擎工作台、57 项分域、15 个自动无障碍视图、v2 契约、性能预算及 91.56 秒合成断线和重启通过。生产健康与回退点已核对。当前构建上的 iPhone Safari 横屏键盘、真实 Linux/Windows 目标专项、人工无障碍和独立安全复核，以及同候选的 24/72 小时测试仍需分别验收。 [模块解耦验收记录](module-decoupling-development-plan.md#r7b-全链路候选验收与交接-1) · [线上部署交接](usr-local-deployment-handoff.md#57-r7b-全链路候选验收2026-12-08)

<a id="linux-dual-history"></a>

## Linux 双端历史复核（2026-12-19）

在 `78c941c` 的 RC 传输层上，经固定回环 SSH 主机公钥建立连接，并通过另一个 CLI 代理连接同一个共享后台。仅对先前专用测试会话执行 `thread/read`，先核对会话和隔离目录，再读取完整历史。两端均有两轮、不同轮次 ID、相同顺序，状态均为 completed，两个合成标记与回答对应，双方 items 完全相同。没有重新发送消息、触发审批或操作业务会话。

`tests/test_transport.py` 的 25 项测试通过，含模拟待审批重放、解决和断开。`scripts/verify-isolated-ssh.py` 在一次性后台通过双连接与单端断开检查。以上不覆盖真实终端 UI 和浏览器同时显示增量、真实审批或 Windows 实机。

## 隔离更新及移动视口复验（2026-12-19）

- `0d4b49f` 从线上前序 `02b5fc4` 的本地副本生成更新候选。独立容器构建、升级通知、首次登录改密、HTTPS/WSS、重启、回退、包内外校验、临时密钥签名验签和 534 个源码文件核对通过。临时公钥允许组写入时按预期拒绝，改用私有权限后通过。未投递至服务。现有 GitHub 三个历史发行均缺完整签名资产。
- Chromium、Firefox 和 WebKit 均通过更新取消与单次确认。三个引擎分别扫描七个合成视图，未发现明确违规。人工查看 Chromium 390×844 浅色截图中待处理卡片与输入区的相对位置，关闭卡片后消息与执行记录可见。返回、关闭、扫描、添加及快捷处理符号已有可访问名称。自动工具对部分对比度及名称仍无结论，未覆盖真机辅助技术。

<a id="linux-live-sync"></a>

## Linux 终端和网页同步复验（2026-12-20）

在独立目录新建一个测试会话。第一条纯文本由原生 CLI 代理发送，收到文本增量。用已打开的 CLI 界面和隔离的 Codex RC 网页分别确认第一轮回复。网页使用 390×844 移动视口、临时 HTTPS、独立账号和数据库，经核验主机公钥的 SSH 通道仅接入该测试会话。

第二条纯文本从网页提交一次，SSH 客户端收到轮次开始、回复增量和完成事件，网页与已打开的 CLI 均显示预期回复，无需刷新。断开后通过 CLI 代理只读复核，历史恰有两轮，均已完成，顺序和回复匹配。首次测试代理退出等待超时，复核时先关闭 WebSocket 再等待子进程，正常退出。未操作业务会话、真实审批或共享后台生命周期。首轮验证的是网页接入时读取历史，第二轮验证的是网页发出后终端实时同步。

同次复验中，Chromium、Firefox、WebKit 各通过 38 项工作台测试。安全、目录授权、二进制发布和 GitHub 更新共 29 项测试通过。双浏览器 HTTPS/WSS 探针使用模拟原生端复核交互和回执丢失，不计入真实审批验收。

## 正式发布门槛（单独验收）

- [x] Linux 隔离会话双端历史及网页发送后终端实时同步，见[复验范围](#linux-live-sync)。
- [ ] 真实审批和 Windows 目标专项须单独授权和验证。
- [x] iPhone Safari 普通标签页与主屏幕 Web App 的主题专项。2026-12-08 由所有者确认通过。[主题验收记录](theme-browser-compatibility-plan.md#45-theme-4-集成记录与接手点)
- [x] 手机横屏软键盘专项。2026-12-08 由所有者确认键盘弹出后的输入区可见性和草稿保留通过。[前端实施记录](frontend-unification-progress.md#浏览器复查第三阶段2026-12-08)
- [ ] 完整移动设备业务流程、人工无障碍检查和独立安全复核。
- [ ] 24 小时基准及 72 小时长稳实际完整运行，不以短测代替。
- [x] [7002 维护部署 272c4a6](usr-local-deployment-handoff.md#142-7002-首次独立签名制品上线2026-12-19) 完成签名包切换、私有备份恢复核验和证书校验。安装及升级失败回退仅在隔离环境演练。
- [ ] 正式发行时在冻结候选上复核上述交付证据及终端设备的证书信任，不在生产主动制造故障。
- [x] 2026-12-19 所有者确认自有代码和文档采用 [GPL-3.0-only](../LICENSE)，署名 Copyright (C) 2026 guohao。
- [ ] 在实际候选包中核对 README 的许可全文、源码链接和 evidence.json 的提交号。验证接收者能下载完整对应源码（含构建和安装脚本），在二进制下载处同时提供明确的源码获取说明。私有提交或依赖源码缺失时须另行提供完整源码，不能仅依赖仓库链接。
- [ ] 按实际发行包复核第三方组件、字体、图标、Python 运行时和原生库。保留适用的版权、许可证与 NOTICE，并核对对应源码的提供方式。锁文件清单不能代替对构建产物的核验。

首次排查时，`requirements.lock` 中的 AsyncSSH 提供 [EPL-2.0](https://www.eclipse.org/legal/epl-2.0/) 或 GPL-2.0-or-later 选项，certifi、py-vapid、pywebpush 标注 [MPL-2.0](https://www.mozilla.org/en-US/MPL/2.0/FAQ/)。前端 `frontend/package-lock.json` 中 DOMPurify 提供 MPL-2.0 或 Apache-2.0 选项。[Pele 和 Lucide 声明](../frontend/public/assets/pele-license.txt) 应原样保留。发行前按冻结版本逐项核对，项目许可证不替代这些条款。

未经授权不删除真实数据、不迁移线上环境，也不创建稳定发行标签。

## v0.0.4 正式版（2026-12-22）

[发行](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.4) 对应 `1f13c1d`，GitHub [Linux release](https://github.com/wanguo99/codex-rc/actions/runs/51072309416) 构建、归档复验与发布成功。公开下载的 Linux x86_64 包 SHA-256 为 `163fe0dab68b724e837778303e3b37b19aa736801d42a79dbae724c3d52c39e6`。核对签名、归档摘要、标签和在线升级前序 v0.0.3 通过。

[主分支 CI](https://github.com/wanguo99/codex-rc/actions/runs/51072309828) 在 pip-audit 失败。Pillow 13.0.0 命中 [CVE-2026-137940](https://osv.dev/vulnerability/GHSA-rr9w-vmjp-9cg9)，当日审计未列修复版本。附件代码未发现受影响的 ImageMath 运算，仍需跟踪上游修复。未禁用检查。更新专项 22 项通过。另一次本机后端全量运行 597 项、跳过 9 项、心跳耗时断言失败 1 项，单独重跑该模块 6 项通过。

### 2026-12-23 同版本重新发布 v0.0.4

经授权将 v0.0.4 从 `1f13c1d` 移到 `b400c7387f8edee78717c45208fd29f7d2f001cb`，替换旧发行 492926813。[发行工作流](https://github.com/wanguo99/codex-rc/actions/runs/51223968215) 成功，[新发行](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.4) 493893170 的四项下载摘要、清单签名及 v0.0.3 基线核对通过。归档 SHA-256 为 `6bf7a7238de40c06e0f233c974e52a3f71885150828be991a68e7beb4b42c4a0`。同版本不自动升级。替换步骤仅用于指定旧发行，完成后从主线移除。

阅读路由使用字面路径后授权清单通过，导出契约无差异。本地后端 599 项，跳过 9 项，未失败。[主线 CI](https://github.com/wanguo99/codex-rc/actions/runs/51223967746) 仍在 pip-audit 失败，本地复核 Pillow 13.0.0 的 CVE-2026-137940，审计未列修复版本。见[维护部署](usr-local-deployment-handoff.md#release-b400c73)。

### 2026-12-27 v0.0.5-rc.1 预发布

[首次构建](https://github.com/wanguo99/codex-rc/actions/runs/51995270319)在指标启动失败清理测试处失败，未生成发行。隔离复现启动失败后数据库扫描仍在执行，调整清理任务的启动顺序并加强回归断言。经授权核对未发布标签后，从 7d09134 重建至 91a7096。[Linux 发行工作流](https://github.com/wanguo99/codex-rc/actions/runs/51997184610)构建、归档和发布通过。[公开预发布版](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.5-rc.1)的四项资产下载摘要、签名、内外层程序摘要与版本均已核验，最新正式版仍为 v0.0.4。

- Linux x86_64 归档 SHA-256 为 `26ba9d25449b11e893e82a819a8499ab2bd8b149c4436ea38e9c49632e88ae2f`。
- 使用数据库 v25，前序提交为 `0ea9d680365c88439c49e35cc67c8d64a1d4d94a`。与发布前核对的 7002 一致，保留手动升级，未在生产安装。GitHub v0.0.4 的 v24 实例须先离线迁移。
- 本地后端 944 项，935 项通过，9 项跳过。前端领域和列表 117 项通过，本地候选首次运行、升级和回退通过。[主分支 CI](https://github.com/wanguo99/codex-rc/actions/runs/51996623868) 在依赖审计失败，本地复核 Pillow 13.0.0 的 CVE-2026-137940，审计未列修复版本，已在发行说明披露。

<a id="preflight-b4df5dc"></a>
### 2026-12-27 v0.0.5 发布前复查

本轮为 `b4df5dc` 的本地构建及 [7002 维护部署](usr-local-deployment-handoff.md#release-b4df5dc)。[主分支 CI](https://github.com/wanguo99/codex-rc/actions/runs/52077006954) 单独记录结果。正式发布门槛仍按冻结的发行包核对。

- Vite 7.3.8、Terser 5.51.4 的全量 npm 审计未报告问题。Pillow 13.0.0 仍有一项上游告警。三套前序构建均确认成品不含 ImageMath 及其原生模块。保留[有期限的审计例外和复查条件](security-review.md#2026-12-27-图片依赖复核)。
- 三个 Linux 包的 README 均包含 GPLv3 全文和对应源码链接，程序摘要与 evidence.json 相符。匿名下载公开源码后，`check-release-source.py` 核对 Git 树的 745 个文件、内容及执行标记通过。
- 以公开 rc.1 为前序的构建复核了 122 项第三方声明，含 81 份不同文本。唯一缺少包内许可的是 http_ece 1.2.1。安装模块与[固定上游提交](https://github.com/martinthomson/encrypted-content-encoding/tree/676b0096206abc8b7689ea714c920a3c9a1d32dc/python/http_ece)逐字节一致，[仓库许可副本](../packaging/notices/http_ece-1.2.1.LICENSE)与上游仅相差文件末尾的空行。正式分发前仍需核对声明、对应源码和下载页。
- 24 小时基准已启动，72 小时长稳待基准通过。真实审批、Windows 目标、移动设备完整流程、人工无障碍、独立安全复核及冻结包复验仍待完成。

<a id="release-005"></a>
### 2026-12-27 v0.0.5 正式发布

首发版本（发行编号 `499333458`，已撤下）当时标为 Latest。当前版本见[同版本重新发布](#reissue-005)。首发标签原指向 `3e168c4a9ef2823a4bfc2e56483a28da658ba13c`。[Linux 发行工作流](https://github.com/wanguo99/codex-rc/actions/runs/52080299323)构建、Ubuntu 22.04 和 24.04 归档复验、发布通过。[主线 CI](https://github.com/wanguo99/codex-rc/actions/runs/52080299021)单独记录。

- 从 GitHub 下载四个公开文件，核对签名清单、SHA256SUMS、包内清单和单文件。Linux x86_64 归档 SHA-256 为 `cd859fc854d81e11f2cc51164bcb92b919de82ed0f037ab0bccd832f50d7e50c`，程序 SHA-256 为 `725cfce1107c3b3637a2769f2ffe7986a9f3abd3874043889c7b596a81e49917`。对应源码归档与标签的 746 个文件内容及执行标记一致。复核 122 项第三方声明、81 份不同许可文本和上节所列 http_ece 许可副本。程序未打入 ImageMath。
- 以公开 v0.0.5-rc.1 为前序，稳定通道发现匹配的 v0.0.5。实包复测首次遇到首页摘要不匹配。构建清单记录前序打包前的首页，公开旧包另带一行构建标记。补充核对旧包提交、实际首页摘要及精确标记，去掉该标记后与前序摘要一致。保留原始文件与签名，92 个前序资源逐一比对通过。隔离首启、HTTPS/WSS、改密、升级、回退均通过。
- v0.0.4 使用[离线迁移](central-m7-operations.md#offline-schema-23)。[7002 专用更新包](usr-local-deployment-handoff.md#staged-005)的前序与 GitHub 包不同。
- [发行说明](releases/v0.0.5.md)已披露依赖告警、未完成的长稳、真实审批、Windows、手机真机、人工无障碍及独立安全复核。此前基准使用 `b4df5dc`，不能作为正式版长稳通过的证据。

<a id="reissue-005"></a>
### 2026-12-27 v0.0.5 同版本重新发布

[GitHub 正式版](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.5)于北京时间 19:02:48 发布为 Latest，发行编号 `499455205`。带注释标签对象 `3c1b234cbd6f7dc554505f6c5395fc64ac3935e0` 指向 `389eb62cfdd31603feb6a85b0cfb4e10a73ed65f`。[Linux 发行工作流](https://github.com/wanguo99/codex-rc/actions/runs/52097335784)构建、归档复验和发布均通过。

- [首次重新构建](https://github.com/wanguo99/codex-rc/actions/runs/52095259168)在共享目录读取测试失败，未发布。修正用例等待的事件，确认实际目录或正文请求已暂停再断开其中一个读取者。隔离注入延迟复测 25 次通过。
- 独立的[主分支 CI](https://github.com/wanguo99/codex-rc/actions/runs/52097261456/job/161089711422)在 `test:operations` 通过 57/58，现有日志摘要未显示失败用例名。本地容器和公开包的该组测试均通过 58/58。另在隔离环境延迟控制接口响应，复现草稿恢复、审批版本切换、操作回执核对三处测试时序问题，无法据此确认云端具体失败项。
- 从 GitHub 下载四个公开文件，核对签名、内外清单、提交和单文件。Linux x86_64 归档 SHA-256 为 `4c4fafe3dd92458cee50bc3473510148b39fca5013ca448737e716f6a3215e31`，程序 SHA-256 为 `4b1266e2c88b6b393cd5a8c5afb8c08bc0e7f4d418ed594de135d88e711ac8e6`。两种公开源码归档均与标签的 746 个文件内容及执行标记一致。复核 122 项第三方声明、81 份不同许可文本及 http_ece 许可副本，确认程序未打入 ImageMath。
- 隔离首启、HTTPS/WSS、改密、从签名前序 v0.0.5-rc.1 升级和回退通过。另验证首发 v0.0.5 手动替换、回退及再次替换。Chromium、Firefox、WebKit 在旧 Service Worker 控制下刷新后保留登录及原主题，验证阶段顺序保存，三端公开包计划与目标专项共 48 项通过。尚未覆盖的实机和长稳项目仍以[发行说明](releases/v0.0.5.md)为准。
- 只读检查确认 v0.0.5-rc.1 可发现匹配的签名包，首发 v0.0.5 不会自动更新至同版本。首发用户须备份后[手动升级](getting-started.md#单文件升级与回退)。v0.0.4 仍须离线迁移。

## 2027-01-02 v0.0.6 正式发布

[GitHub 正式版](https://github.com/wanguo99/codex-rc/releases/tag/v0.0.6)于北京时间 07:54:05 发布为 Latest，发行编号 `507041436`。带注释标签对象 `572731b4b3eeb029749e324b063dca872618e560` 指向 `09a38c5863e25d28d75f6d10c54980ab50c064bf`。沿用原版 Web、Python 后端和数据库 v25，未合入联调分支，未更新 7002。

- [第一次标签构建](https://github.com/wanguo99/codex-rc/actions/runs/53207668037)指向仍标为 0.0.5 的 `2ab97024`，因缺少升级前序而停止，未生成发行包。修正版本和前序后，经所有者授权仅重建该标签。[主线 CI](https://github.com/wanguo99/codex-rc/actions/runs/53208940751)及[正式发行的构建、归档和签名](https://github.com/wanguo99/codex-rc/actions/runs/53214779852)均通过。匿名下载的源码包与 Git 树中 1,167 个文件逐项一致。
- 本地同提交完整打包通过。工作台分域 478/478，操作测试 74/74，主题偏好与多标签会话回归在 Chromium、Firefox、WebKit 通过。开发和打包环境各发现 1,055 项 Python 测试，均为零失败、10 项条件跳过。宿主机补跑隔离 tmux 时首次因套接字路径过长失败，缩短测试目录后原有 4 项全过。余下 9 项需要 Windows。
- 匿名下载四个公开资产，核对 GitHub 摘要、Ed25519 签名、归档内外校验清单和程序内嵌身份。公开 Linux x86_64 归档为 50,213,204 字节，SHA-256 为 `165092a9c45a277ef787107a94dc1445a1025eb92c9c33990e9774011cef3160`。程序 SHA-256 为 `b912baf5cd8a5dc493e03ab7149a62068f032f1268f8b62b2eb55d52fe37dd7b`，与本地验收程序逐字节一致。本地归档与公开归档解包后仅 `evidence.json` 的 `coldRunSeconds` 和相应的 `SHA256SUMS` 有差异。
- 以公开的 v0.0.5 重新发布版（`389eb62cfdd31603feb6a85b0cfb4e10a73ed65f`）核对更新签名、前序和数据库版本。用两版公开程序在隔离环境验证首次启动、HTTPS/WSS、改密、升级及回退，均通过。首发 v0.0.5 仍需按[发行说明](releases/v0.0.6.md)手动更新。
- npm 在线审计零告警。Python 审计仍报告 Pillow 13.0.0 的 CVE-2026-137940，已核验公开程序及内嵌 Python 模块均不含 `ImageMath` 和 `_imagingmath`。[临时例外](security-review.md#2026-12-27-图片依赖复核)到 2027-01-15 UTC，若修复提前可用须提前复核。真实审批、Windows 目标、移动真机完整流程、人工无障碍、独立安全复核和 24/72 小时长稳仍单独待验。
