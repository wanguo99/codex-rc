# Codex RC

[![CI](https://github.com/wanguo99/codex-rc/actions/workflows/ci.yml/badge.svg)](https://github.com/wanguo99/codex-rc/actions/workflows/ci.yml)

**面向 Codex CLI 的自托管 Web 远程会话管理工具。**

Codex RC（Remote Control）让你继续在 Linux 或 Windows 终端使用 Codex，同时通过电脑、平板或手机浏览器查看和管理自己的会话。它接入 Codex 原生共享 App Server，不替代 Codex，不需要在每台目标设备安装额外的 RC 客户端。

> **当前版本为 [0.0.5](docs/releases/v0.0.5.md)。** 展开侧栏可在左上角 Codex RC 名称下查看版本号。基础共享后台接入及部分真实设备场景已验证。下载和详细验收范围见 [GitHub Releases](https://github.com/wanguo99/codex-rc/releases) 与[发布验收清单](docs/release-checklist.md)。

工作台会在待答详情无法核实时暂停作答，支持手动重新核验。关于断线恢复、额度刷新与上传中断后的处理，请参阅[用户功能手册](docs/user-guide.md#异常后继续会话)。

服务部署使用 Linux x64 单文件，源码用于开发和构建。Windows 服务端构建已停用，Linux 服务仍可通过 SSH 接入 [Windows 目标](docs/getting-started.md#windows-原生目标)。[当前交接](docs/enterprise-refactor-work-plan.md#当前接手点) · [旧版桌面控制台记录](docs/windows-desktop.md)

本分支另提供 [Rust 命令行试用版](docs/rust-rc-server.md)，本轮验收范围为 Linux x64 服务端及 Linux、Windows SSH 目标，直接使用主线 Web 工作台。请使用独立新目录和测试账号。Linux 隔离验收已覆盖[账号注册、找回、设备撤销和操作回执](docs/progress/backend-p0.md)、[SSH 环境授权、专用密钥轮换和断线恢复](docs/progress/backend-p1.md)、[会话发现、历史阅读与双设备重连](docs/progress/backend-p2.md)。试用旧 Rust 数据前请备份完整专属目录，个人库升级后旧程序无法直接打开。Windows 和 Apple Silicon Mac 服务端另行验收。

**试用限制**　Rust 程序仍标为 0.0.4，内嵌主线 0.0.5 工作台。[手动排序与设置保存](docs/progress/backend-p5.md)已通过隔离验证。服务重启期间若出现「暂时无法核验登录」，请在服务恢复后点击「重新连接」。[自动恢复提示和二次进入已读](docs/progress/backend-023-final.md)已在隔离环境复验，真实设备、独立审计与长稳另验。参阅[当前进度](docs/progress/backend.md)和[后端交接](docs/progress/backend-handoff.md)。[历史功能清单](docs/feature-inventory/README.md)与[跨项目方案对照](docs/feature-inventory/comparison/README.md)提供逐项依据，也可下载[单文件网页](docs/feature-inventory/index.html)离线筛选。

> 从旧版本升级前请先检查数据库版本。当前源码使用 schema 25，已有 schema 21 至 24 的部署（包括公开 v0.0.4）需先[在隔离副本上升级并核对授权](docs/central-m7-operations.md#offline-schema-23)。含 `prepare-upgrade` 的新版单文件可一次完成停服后的备份、副本迁移和授权预检，保留原库供回退。

> 从旧库导入的 SSH 连接缺少原验证证明时会保持离线。请由所有者在「连接管理」核实设备并点击「连接」。[查看恢复条件](docs/central-m7-operations.md#offline-schema-23)

[快速开始](#快速开始) · [部署方式](#部署方式) · [文档](docs/index.md) · [统一功能清单](docs/product-inventory/README.md) · [Rust 后端进度](docs/progress/backend.md) · [问题反馈](https://github.com/wanguo99/codex-rc/issues)

<a id="统一工作台"></a>

## 功能特性

- **统一会话工作台**：实时发现已加载会话、浏览历史、手动恢复、新建会话及查看消息时间；独立加载授权设备、优先展示活跃会话和恢复此前打开的会话；历史目录默认每目标 30 条，滚动继续加载，保留原始 Thread ID。
- **[跨设备手动排序](docs/user-guide.md#session-order)**。手机长按会话拖动，电脑可拖动或按上下键。置顶区和普通区都能混排不同 SSH 账号的会话，顺序在同一 RC 账号和工作区内同步。
- **分轮读取聊天记录**。先显示最新一轮，数据量允许时再补前两轮。发送后在原气泡更新状态。切回最近的会话时，核验权限后恢复已读内容和阅读位置，同时核对最新消息。大轮次按页读取，历史故障与实时订阅、审批分开处理。
- **[自动重连与更新提示](docs/user-guide.md#foreground-reconnect)**。切回原标签页后，工作台按需重连并重新核验当前会话。[更新提示](docs/user-guide.md#service-notice)随主题配色，手机列表页在标题栏显示重连状态，重连后检测前端构建变化，有新资源时等待草稿处理完毕、工作台空闲后自动刷新。页面仍在时保留输入草稿，未加载的历史会话仍由你手动恢复。
- **新建会话**可选择常用目录，或通过 SFTP [浏览和新建项目目录](docs/user-guide.md#workspace-picker)。确认工作目录后可填写会话名，再创建空白会话。
- **手机跟进任务**。在手机聊天页左滑，或点对话顶部的清单图标打开[工作计划浮窗](docs/mobile-plan-goal-flow.md#工作计划浮窗)。顶部三个按钮并排显示，分别用于切换 Plan 模式、生成或更新计划、[创建或执行任务目标](docs/mobile-plan-goal-flow.md#手机界面)。同一会话的模式在手机和电脑间同步。可在「系统设置 → 交互」更改手机左滑的去向，单独隐藏计划按钮、终端按钮或 Plan 模式开关。可选「仅创建目标」或「创建并开始」，后者会检查 Codex 是否已开工。支持目标附件的设备可在确认后保存最多 30,000 字符的长目标。可以边看计划边发消息，手机右滑返回上一级。在「…」中也可查看[任务目标和子智能体](docs/user-guide.md#任务进度)。执行中可请 Codex [按阶段更新进度](docs/mobile-plan-goal-flow.md#按阶段跟踪进度)，已完成的阶段自动打勾。更新或重新生成计划时，浮窗会区分消息已发送和清单已收到。新清单通过检查前保留原进度。点「全部阶段」右侧的排序按钮可切换到「未完成优先」。可[开关目标账号的计划工具](docs/user-guide.md#计划工具设置)，在空闲时按引导[应用到原会话](docs/user-guide.md#应用到原会话)。连接详情还会区分 SSH、Codex 后台、实时消息和历史读取故障。
- **[自定义会话菜单](docs/user-guide.md#自定义会话菜单)**。手机全屏列出当前会话的全部操作，常用按钮放在下方，方便单手点按。电脑端默认显示前四项，可点「展开」查看更多。两区可以分别拖动排序，常用按钮可增删，保存后在同一账号的手机和电脑间同步。从菜单打开工作计划或任务目标后，手机右滑返回原菜单，再右滑回到聊天。
- **核对删除范围**。单个会话永久删除前可检查占用，查看有权访问的关联会话及状态。符合条件的终端侧聊需逐个选择、再次确认才能一起删除。
- **按需打开终端**。管理员启用独立 SSH 终端后，可在会话内添加和切换终端。手机支持命令键盘和系统键盘。支持 tmux 的 Linux 目标可以跨设备接回。点「… → 常用操作」中的终端状态可[单独刷新](docs/user-guide.md#会话内-ssh-终端)，全部结束后提示消失。临时终端会提示断网风险。
- **提交结果可核对**。发送、新建会话或批量操作遇到回包丢失时，工作台按原 ID 查询结果。多端普通消息按 RC 收到的顺序提交，当前轮次仍在执行时可追加指令。已指定的轮次被替换时保留草稿，等待核对。审批内容变更后，旧选择失效。[查看操作与草稿说明](docs/user-guide.md#receipts)
- **SSH 统一接入**：本机和远端的 Linux、Windows 原生设备均通过授权 SSH 接入。所有 Web 账号共享单进程 128 个 SSH 环境连接名额，验证中的连接也占用名额。标准 Linux 和 Windows 默认后台缺失时支持通过已认证的 SSH 连接启动。同一账号的各页面共享目标的 SSH 连接，手动断开前会提示影响范围，断开后须手动重连。每个在线目标复用一条持久连接，支持使用已验证的保存凭据一键连接、登录后自动重连及会话自动订阅。短暂断线时默认最多尝试五次。可在连接详情[关闭自动连接或明确开启扩展恢复](docs/user-guide.md#ssh-reconnect)，后者允许有效登录期间在服务重启后继续等待设备并在确认标准后台缺失时尝试一次启动。
- **个人部署**可启用[Linux 和 Windows 内网设备的首次 SSH 指纹确认](docs/deployment-reference.md#私有网段内首次连接-linux)。共享后台明确处于未登录或 API Key 模式时，会话操作仍可使用，由目标 Codex 配置决定模型能力。
- **人工交互**支持审批摘要、按需查看详情、原生权限选项和键盘确认。手机浮窗默认收起，按屏幕高度抬高操作区。已核验的[子代理审批](docs/user-guide.md#child-approvals)显示在所属主会话，审批始终由人确认。Codex 一次提出多个问题时，[每题都有独立卡片](docs/user-guide.md#question-cards)，异步问题可按任意顺序答复。普通聊天消息和补充指令不会关闭问题。异步提问可[收起保留或逐题关闭](docs/user-guide.md#interaction-close)。关闭本题会同步到同一账号的 RC 页面，不发送答案。[待处理列表暂时读不到时](docs/user-guide.md#pending-refresh)，保留红点和草稿，核实状态后再允许提交。
- **聊天体验**支持[消息即时显示、失败后手动重发与跨设备输入核对](docs/user-guide.md#message-delivery)、流式 Markdown、[Mermaid 流程图预览和缩放](docs/user-guide.md#flowcharts)、表格自动折行与分块复制、消息分页、长回复开头与最新消息跳转、已加载消息查找定位、轮末开关实时查看命令、输出和 Diff、[图片粘贴、自动压缩与历史预览](docs/user-guide.md#message-attachments)、UTF-8 文本附件、[超限确认与按所选目录核验的 SFTP 批量上传](docs/user-guide.md#message-attachments)、历史输入、常用提示词、任务计时、耗时记录、24 小时制完成时间及显式停止。
- **会话整理**使用一张列表，默认显示全部设备的会话。切换到「状态 → 活跃会话」可查看当前已加载的会话。支持搜索、置顶、重命名和受保护的批量管理。置顶会话排在普通会话之前，两组用细线分隔。[会话勿扰](docs/user-guide.md#session-mute)在同一 RC 账号的在线设备间同步，保留实时消息，关闭该会话的消息提示、交互提醒和系统推送。未开启勿扰的会话统一遵循账号的交互显示设置。不同 RC 账号共用同一 SSH 用户时，置顶和勿扰设置各自独立。已列出的活跃与历史会话可一起按[最后输入或最后消息时间排序](docs/user-guide.md#session-time-order)。
- **运行信息**：模型、推理强度、Fast、命名权限模式及上下文、账号额度、重置时间和倒计时。上一轮因额度用完而失败时，工作台会在[核实额度恢复后重新允许发送](docs/user-guide.md#quota-recovery)。可用能力取决于目标 Codex 版本。
- **托管更新**支持一键检查 GitHub 和[已登记的本地签名包](docs/shared-release.md#本地签名包作为托管更新源)，自动选择当前可安装的最高版本。优先使用公开订阅和发布包直链，无需 GitHub Token。已有托管部署需同步更新独立升级组件。
- **账号与反馈**：独立 Web 账号、[多账号选择与密码自动填充](docs/getting-started.md#记住账号与填充密码)、角色管理、个人连接隔离。通过「系统设置 → 更新」查看版本并前往 GitHub 提交问题。托管部署可由服务所有者启用[本地签名包](docs/shared-release.md#本地签名包作为托管更新源)，与 GitHub 共用更新进度和失败回退流程。
- **响应式界面**：同一账号和工作区的个人设置在手机和电脑间共享，窗口状态由各设备分别保留。深色、浅色和跟随系统主题，刷新已登录的工作台时从首屏沿用该标签页的主题。桌面侧栏与会话列表并排，鼠标移入时展开，可用底部按钮固定并在刷新后恢复。侧栏底部的头像打开账户菜单，手机点击会话列表左上角的三横线按钮打开导航抽屉，横竖屏进入会话均使用单独聊天窗口，返回列表即可切换会话。桌面可拖动列表与聊天区之间的分隔线调整列表宽度，并在「系统设置 → 外观」按百分比调整桌面正文宽度。同站点的标签页共享一个登录，通过统一身份协调器核验设备绑定和恢复。正常读写复用同一页面身份上下文，每个 API 仍由服务端授权，未核验状态禁止普通写入。

## 部署方式

Codex RC 在 Linux 上运行。每个 Web 账号管理自己的授权环境。**所有会话都通过 SSH 接入，包括运行 Codex RC 的本机。**

| 连接 | 接入方式 |
| --- | --- |
| 本机 Linux | 经核验的 SSH 连接（可使用本机回环地址），固定目标 Socket |
| 远程 Linux | 经核验的 SSH 用户及固定 Socket |
| Windows 原生 | 经核验的 SSH 用户及官方 Codex 代理 |

默认地址为 `https://127.0.0.1:6202/`，登录页为 `/login`。启动时无需选择模式。服务进程不会直接打开本机 Codex Socket。当前源码的 [v2 接口与升级说明](docs/single-service-implementation.md)列出了部署探测、启动命令和已有数据的处理方式。

Linux x64 发行候选将前端、Python 运行时和依赖打入单一可执行文件 `codex-rc`，随[离线使用说明](examples/linux/README.md)、公开配置模板、systemd 用户服务模板和校验清单提供 `codex-rc-linux-amd64.tar.gz`。通过独立 Linux 候选构建交付，不依赖 Windows 打包成功。详见[单文件候选说明](docs/getting-started.md#单文件候选)。

## 工作原理

```mermaid
flowchart LR
    Client["桌面 / 手机浏览器"] <-->|"HTTPS / WSS"| RC["Codex RC"]
    RC -->|"SSH · 固定控制 Socket"| Linux["Linux · Codex App Server"]
    RC -->|"SSH · 官方 Codex 代理"| Windows["Windows · Codex App Server"]
    LinuxTUI["Linux Codex CLI"] <--> Linux
    WindowsTUI["Windows Codex CLI"] <--> Windows
```

前端采用 Vue 3 / TypeScript，后端采用 Python / FastAPI，通过官方 App Server JSON-RPC 订阅和控制会话。SQLite 保存 RC 的账号、设备登记、授权、加密 SSH 凭据、连接尝试、偏好和操作记录。个人设置和手动上翻的阅读进度使用[独立 SQLite 数据库](docs/architecture-overview.md#personal-state)，默认跨设备同步。后端根据当前 SSH 通道和 Codex 握手提供在线状态，服务重启后重新验证连接。Codex 会话历史继续由共享 App Server 管理。

会话写操作由后端执行服务统一复核授权、按操作 ID 防止重复执行，并记录结果供页面核对。 [架构说明](docs/architecture-overview.md)

## 快速开始

### 环境要求

- RC 服务端运行在 Linux x86_64。单文件候选无需另装 Python、Node.js、npm 或 Docker。开发机和 CI 通过 [Devtool 与 Docker](docs/build-framework.md) 构建，Linux 候选在 Ubuntu 22.04 打包、Ubuntu 24.04 复验。
- 目标设备：兼容的 Codex CLI、共享 App Server 和可从服务主机访问的 SSH 服务。
- 基础联调以已有 0.173.0 协议验证为基线；不保证所有 Codex 版本和实验性接口兼容。

### 1. 下载并启动

从 [GitHub Releases](https://github.com/wanguo99/codex-rc/releases) 下载 `codex-rc-linux-amd64.tar.gz` 与 `SHA256SUMS`。开发验证可使用[源码构建](docs/getting-started.md#1-构建)或 [Linux 构建工作流](https://github.com/wanguo99/codex-rc/actions/workflows/linux-release.yml) 的候选资产。

在包含 tar.gz 和校验清单的下载目录执行：

```bash
sha256sum -c SHA256SUMS
mkdir codex-rc-linux
tar -xzf codex-rc-linux-amd64.tar.gz -C codex-rc-linux
cd codex-rc-linux
sha256sum -c SHA256SUMS
cp codex-rc.toml.example codex-rc.toml
chmod 600 codex-rc.toml
./codex-rc -c codex-rc.toml
```

首次启动须在普通用户的交互终端完成。程序生成私有状态、一次性管理员密码及本机 TLS 证书。在同一主机访问 `https://127.0.0.1:6202`，核对并信任证书后以 `admin` 登录并改密。配置文件可按需调整，状态目录默认为 `~/.config/codex-rc/central`，不随程序替换。

### 2. 部署及升级

[单文件安装、systemd 用户服务和升级指南](docs/getting-started.md#单文件候选)提供可直接使用的模板和步骤。源码构建后也应部署可执行文件；已有部署必须核对配置和私有备份，不能直接覆盖现有服务。源码开发步骤见[源码构建](docs/getting-started.md#1-构建)。

### 3. 准备 Codex 设备并连接

以目标设备实际运行 Codex 的用户在普通终端检查共享后台：

```bash
codex --version
codex app-server daemon version
# 仅当共享后台尚未启动时执行
codex app-server daemon start
```

本机也须启用 SSH 服务并通过相同登记流程；同服务 Linux 账号须由部署者明确授予同账号 SSH 权限。在工作台打开 **侧栏 → 使用教程**，按 Linux 或 Windows 平台完成 OpenSSH 安装、认证和主机身份核验，再点击「添加 Codex 设备」。Windows 和非默认端口可在「高级设置」中选择。用户只能访问经授权的设备及账号，不能添加任意未核验目标。独立「使用教程」还包含 [FRP 与 Tailscale 远程访问配置](docs/remote-access-guide.md)。

终端可通过共享后台继续使用会话：

```bash
codex --remote 'unix://'
codex resume --remote 'unix://' SESSION_ID
```

未加载历史须明确恢复；独立后台中的运行中会话不会自动迁入。详细说明见[设备连接指南](docs/getting-started.md#4-连接目标设备)及[用户功能手册](docs/user-guide.md)。

## 文档

| 文档 | 说明 |
| --- | --- |
| [快速开始与部署指南](docs/getting-started.md) | 安装、首次登录、Linux/Windows 接入、HTTPS 和用户服务 |
| [用户功能手册](docs/user-guide.md) | 会话、交互、账号、布局及功能限制 |
| [配置与运维参考](docs/deployment-reference.md) | 完整配置、凭据、迁移、备份及回退 |
| [统一发布入口](docs/shared-release.md) | 多个维护账号可独立签名发布。Linux 单文件内置发行公钥和版本检测，默认每天提示。托管服务可由获授权管理员选择手动或自动升级 |
| [架构与协议参考](docs/architecture-overview.md) | App Server、API 及事件契约 |
| [项目反馈](docs/support-tickets.md) | 提交问题与隐私说明 |
| [消息时间线设计与进展](docs/conversation-timeline-design.md) | 发送回显、历史分页、切换缓存与断线恢复 |
| [完整文档索引](docs/index.md) | 开发计划、架构设计、验证及维护记录 |
| [变更日志](CHANGELOG.md) · [发布验收](docs/release-checklist.md) | 版本与发布状态 |

## 安全与限制

多个 Web 账号可各自验证并同时绑定同一普通 SSH 账号，分别管理连接和凭据，共享该 SSH 身份可访问的原生会话。

同一站点的浏览器标签页共享登录。换账号请先退出，其他浏览器和设备可独立登录。审批和问答在工作台内实时提醒，还可以在[系统设置中开启通知](docs/user-guide.md#notifications)，使用系统 Web Push 或可选的 Bark 备用通道。工作台可见时，本设备暂停自动推送。浏览器展示 Web Push 前会再次核对勿扰设置和交互是否仍待处理。升级时请移除旧的 `push_contact` 配置。schema 21 至 24 的部署需要[离线升级到 25](docs/central-m7-operations.md#offline-schema-23)，恢复后须重新登录。

- 默认仅监听本机；远程访问推荐可信局域网或 VPN，使用可信 HTTPS，限制 SSH 来源并核验主机 Ed25519 公钥。
- Web 身份和目标 SSH 身份分离，平台管理员权限不会自动授予他人的会话或系统账号权限。
- 保留 Codex 沙箱及审批流程，所有审批与会话写入均需明确用户操作；断线不会自动重放操作或终止 Codex。
- 可选的[会话内 SSH 终端](docs/user-guide.md#会话内-ssh-终端)默认关闭，开启后允许已授权目标账号使用完整 Shell 权限，包括[指定所有者绑定的服务账号](docs/central-local-target.md#同服务-linux-账号)。RC 不强制接管独立后台。运行中、等待交互、状态未知或存在活跃引用的会话禁止永久删除；永久删除只做模拟验收。
- 当前面向可信、自托管环境；尚未完成全部正式安全、实际移动设备及长稳发布门槛。

安全问题请参阅 [SECURITY.md](SECURITY.md)，不要在公开 Issue 提交真实凭据、会话内容或私有路径。

## 开发与贡献

欢迎提交问题、建议及改进。开发前请阅读 [AGENTS.md](AGENTS.md)，优先使用隔离模拟环境复现问题。

Linux x86_64 开发机使用有 Docker 权限的普通账号，准备 Git、Bash、curl、GNU coreutils 和 Python 3.11+。在可信检出中核对[工具来源和摘要](docs/tools/devtool.md)，首次选择原版 Web 与 Python 后端。

```bash
sha256sum -c devtool.sha256
./devtool config set -b config-origin-backend-origin-frontend
./devtool build
./devtool build test
```

只构建 Web 可执行 `./devtool build frontend`。默认构建按工作区实际内容生成 `output/config-origin-backend-origin-frontend/target/backend/codex-rc`。测试分组、离线缓存和候选生成方式见[构建指南](docs/build-framework.md)。

维护人员可使用 `python3 scripts/inspect-build-artifacts.py --root .local` 或 `python3 scripts/inspect-build-artifacts.py --release-root /path/to/deployment` 只读预览历史依赖和发布版本保留情况；详见[维护重构计划](docs/maintenance-refactor-plan.md)。

请在 PR 中说明修改原因、影响范围、测试结果和兼容性；UI 修改可附脱敏截图。[完整开发与验证流程](docs/index.md#开发与验收)；[GitHub Issues](https://github.com/wanguo99/codex-rc/issues)。

## 许可证与声明

Copyright (C) 2026 guohao

codex-rc 自有代码和文档采用 [GNU 通用公共许可证第 3 版](LICENSE)（`GPL-3.0-only`，仅第 3 版）。允许商用、修改和再分发，不提供担保。分发受该许可约束的修改版时须沿用相同许可，分发二进制时须按第 6 条向接收者提供对应源码。第三方依赖和资源仍适用各自的许可证。

Codex RC 是独立项目，并非 OpenAI 官方产品；Codex 的账户、模型及服务使用遵循其原有条款。[Codex 官方项目](https://github.com/openai/codex) · [App Server 文档](https://developers.openai.com/codex/app-server)
