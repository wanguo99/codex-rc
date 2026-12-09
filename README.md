# Codex RC

[![CI](https://github.com/wanguo99/codex-rc/actions/workflows/ci.yml/badge.svg)](https://github.com/wanguo99/codex-rc/actions/workflows/ci.yml)

**面向 Codex CLI 的自托管 Web 远程会话管理工具。**

Codex RC（Remote Control）让你继续在 Linux 或 Windows 终端使用 Codex，同时通过电脑、平板或手机浏览器查看和管理自己的会话。它接入 Codex 原生共享 App Server，不替代 Codex，不需要在每台目标设备安装额外的 RC 客户端。

> **项目状态：开发候选版 1.0.0-rc.5。** 基础共享后台接入及部分真实设备场景已验证；不代表稳定发布或生产级安全认证。详细边界见[发布验收清单](docs/release-checklist.md)。

当前开发和维护部署优先支持 Linux。Linux x64 单文件及 Windows x64 桌面控制台保留候选代码和验收记录，Windows 后续开发与实机验收暂缓。[当前交接](docs/enterprise-refactor-work-plan.md#当前接手点) · [桌面控制台指南](docs/windows-desktop.md)

[快速开始](#快速开始) · [部署方式](#部署方式) · [文档](docs/index.md) · [问题反馈](https://github.com/wanguo99/codex-rc/issues)

<a id="统一工作台"></a>

## 功能特性

- **统一会话工作台**：实时发现已加载会话、浏览历史、手动恢复、新建会话及查看消息时间；独立加载授权设备、优先展示活跃会话和恢复此前打开的会话；历史默认每目标 30 条，滚动继续加载，保留原始 Thread ID。
- **SSH 统一接入**：本机和远端的 Linux、Windows 原生设备均通过授权 SSH 接入。标准 Linux 默认后台缺失时支持受限启动并重连；每个在线目标复用一条持久连接，支持使用已验证的保存凭据一键连接、登录后自动重连、掉线后的受控恢复及会话自动订阅。
- **人工交互**：待审批红点和非模态交互横幅、原生权限选项、审批摘要与按需查看完整详情、结构化问答、自定义答案及键盘确认。收到审批不会自动批准。
- **聊天体验**：原生文本增量实时输出、消息分页、已加载消息查找定位、Markdown、轮末开关实时查看命令、输出和 Diff、图片粘贴、UTF-8 文本文件附件、经 SFTP 上传文件到会话工程目录、历史输入、常用提示词、任务计时、完成耗时记录及显式停止。
- **会话整理**：搜索、筛选、目录视图、活跃视图、置顶、重命名、排序和受保护的批量管理。
- **运行信息**：模型、推理强度、Fast、命名权限模式及上下文、账号额度和重置时间；可用能力取决于目标 Codex 版本。
- **账号与工单**：Central 独立 Web 账号、角色及浏览器设备管理、个人连接隔离、工单提交和管理员处理。
- **响应式界面**：深色、浅色和跟随系统主题，刷新已登录的工作台时从首屏沿用该标签页的主题。桌面侧栏与会话列表并排，鼠标移入时展开，可用底部按钮固定并在刷新后恢复。侧栏底部的头像打开账户菜单，手机从会话列表左上角点击头像打开导航抽屉。桌面可拖动列表与聊天区之间的分隔线调整列表宽度，并在界面设置调整聊天区左右页边距。保留独立标签页账号登录，通过统一身份协调器核验设备绑定和恢复。正常读写复用同一页面身份上下文，每个 API 仍由服务端授权，未核验状态禁止普通写入。

## 部署方式

Codex RC 采用唯一 Central 架构。在 Linux 运行 RC 服务，通过 Web 账户管理明确授权的 SSH 连接。**所有会话都通过 SSH 接入，包括运行 RC 的本机**，不再提供代理直接连接本机 Unix Socket 的方式：

| 连接 | 接入方式 |
| --- | --- |
| 本机 Linux | 经核验的 SSH 连接（可使用本机回环地址），固定目标 Socket |
| 远程 Linux | 经核验的 SSH 用户及固定 Socket |
| Windows 原生 | 经核验的 SSH 用户及官方 Codex 代理 |

默认 HTTPS 地址为 https://127.0.0.1:6202。独立 Local、combined 以及 Central 本机 Unix Socket 直连均已退役；旧版本可从 Git 历史追溯，不提供旧模式运行入口。

跨平台单文件候选将前端和 RC 运行时打入 Linux x64 与 Windows x64 可执行文件。候选下载、首次启动和验收范围见[单文件候选说明](docs/getting-started.md#单文件候选)。

## 工作原理

```mermaid
flowchart LR
    Client["桌面 / 手机浏览器"] <-->|"HTTPS / WSS"| RC["Codex RC · Central"]
    RC -->|"SSH · 固定控制 Socket"| Linux["Linux · Codex App Server"]
    RC -->|"SSH · 官方 Codex 代理"| Windows["Windows · Codex App Server"]
    LinuxTUI["Linux Codex CLI"] <--> Linux
    WindowsTUI["Windows Codex CLI"] <--> Windows
```

前端采用 Vue 3 / TypeScript，后端采用 Python / FastAPI，通过官方 App Server JSON-RPC 订阅和控制会话。SQLite 保存 RC 的账号、设备登记、授权、加密 SSH 凭据、连接尝试、偏好和操作记录。后端根据当前 SSH 通道和 Codex 握手提供在线状态，服务重启后重新验证连接。Codex 会话历史继续由共享 App Server 管理。

会话写操作由后端执行服务统一复核授权、按操作 ID 防止重复执行，并记录结果供页面核对。 [架构说明](docs/architecture-overview.md)

## 快速开始

### 环境要求

- RC 服务端：Linux、Python 3.11+、Node.js 20.19+ / 22.12+（构建前端用）、Git、OpenSSL。CI 使用 Python 3.13 与 Node.js 22。
- 目标设备：兼容的 Codex CLI 和已运行的共享 App Server；Central 远程设备还需可达的 SSH 服务。
- 基础联调以已有 0.173.0 协议验证为基线；不保证所有 Codex 版本和实验性接口兼容。

### 1. 获取源码并构建

```bash
git clone https://github.com/wanguo99/codex-rc.git
cd codex-rc

python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
npm --prefix frontend ci
npm --prefix frontend run build
```

### 2. 初始化 Central

首次安装可按以下步骤启动本机开发验证服务（使用当前非 root 用户；已有部署不要重新初始化）：

```bash
umask 077
export CODEX_RC_CENTRAL_DIR="$HOME/.config/codex-rc/central"
scripts/codex-rc init-central
scripts/codex-rc init-vault
.venv/bin/python scripts/init-dev-config.py --config-dir "$CODEX_RC_CENTRAL_DIR"

cp -n examples/central.toml "$CODEX_RC_CENTRAL_DIR/central.toml"
```

编辑该 TOML，按需填写选项（mode 可省略）。然后校验并启动：

```bash
scripts/codex-rc -c "$CODEX_RC_CENTRAL_DIR/central.toml" --check
scripts/codex-rc -c "$CODEX_RC_CENTRAL_DIR/central.toml"
```

从同一主机访问 `https://127.0.0.1:6202`。使用初始化时设置的账号与密码，首次登录须修改密码。开发证书必须独立核验并显式信任，不要跳过 TLS 校验。

如使用可信局域网、公网 HTTPS、systemd 或现有服务升级，请按[快速开始与部署指南](docs/getting-started.md)执行。配置模板：[Central](examples/central.toml)。

### 3. 准备 Codex 设备并连接

以目标设备实际运行 Codex 的用户在普通终端检查共享后台：

```bash
codex --version
codex app-server daemon version
# 仅当共享后台尚未启动时执行
codex app-server daemon start
```

本机也须启用 SSH 服务并通过相同登记流程；同服务 Linux 账号须由部署者明确授予同账号 SSH 权限。Central 中打开 **连接管理 → 使用教程**，按 Linux 或 Windows 平台完成 OpenSSH 安装、认证和主机身份核验，再在「连接」添加设备。用户只能访问经授权的设备及账号，不能添加任意未核验目标。

终端可通过共享后台继续使用会话：

```bash
codex --remote 'unix://'
codex resume --remote 'unix://' SESSION_ID
```

未加载历史须明确恢复；独立后台中的运行中会话不会自动迁入。详细说明见[设备连接指南](docs/getting-started.md#4-连接目标设备)及[用户功能手册](docs/user-guide.md)。

## 文档

| 文档 | 说明 |
| --- | --- |
| [快速开始与部署指南](docs/getting-started.md) | 安装、模式选择、Linux/Windows 接入、HTTPS 和用户服务 |
| [用户功能手册](docs/user-guide.md) | 会话、交互、账号、布局及功能限制 |
| [配置与运维参考](docs/deployment-reference.md) | 完整配置、凭据、迁移、备份及回退 |
| [统一发布入口](docs/shared-release.md) | 受信任维护账号共用构建、发布及失败回退 |
| [架构与协议参考](docs/architecture-overview.md) | App Server、API 及事件契约 |
| [工单中心](docs/support-tickets.md) | 工单工作流及 API |
| [完整文档索引](docs/index.md) | 开发计划、架构设计、验证及维护记录 |
| [变更日志](CHANGELOG.md) · [发布验收](docs/release-checklist.md) | 版本与发布状态 |

## 安全与限制

- 默认仅监听本机；远程访问推荐可信局域网或 VPN，使用可信 HTTPS，限制 SSH 来源并核验主机 Ed25519 公钥。
- Web 身份和目标 SSH 身份分离，平台管理员权限不会自动授予他人的会话或系统账号权限。
- 保留 Codex 沙箱及审批流程，所有审批与会话写入均需明确用户操作；断线不会自动重放操作或终止 Codex。
- 不是通用远程 Shell，也不支持强制接管独立后台。运行中、等待交互、状态未知或存在活跃引用的会话禁止永久删除；永久删除只做模拟验收。
- 当前面向可信、自托管环境；尚未完成全部正式安全、实际移动设备及长稳发布门槛。

安全问题请参阅 [SECURITY.md](SECURITY.md)，不要在公开 Issue 提交真实凭据、会话内容或私有路径。

## 开发与贡献

欢迎提交问题、建议及改进。开发前请阅读 [AGENTS.md](AGENTS.md)，优先使用隔离模拟环境复现问题。

```bash
.venv/bin/pip install -r requirements-dev.txt
PYTHONPATH=backend .venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/ruff check backend tests scripts
npm --prefix frontend run test:domain
npm --prefix frontend run test:assets
npm --prefix frontend run build
# 首次浏览器测试需要安装 Playwright Chromium
(cd frontend && npx playwright install chromium)
npm --prefix frontend run test:browser
```

维护人员可使用 `python3 scripts/inspect-build-artifacts.py --root .local` 或 `python3 scripts/inspect-build-artifacts.py --release-root /path/to/deployment` 只读预览历史依赖和发布版本保留情况；详见[维护重构计划](docs/maintenance-refactor-plan.md)。

请在 PR 中说明修改原因、影响范围、测试结果和兼容性；UI 修改可附脱敏截图。[完整开发与验证流程](docs/index.md#开发与验收)；[GitHub Issues](https://github.com/wanguo99/codex-rc/issues)。

## 许可证与声明

仓库尚未确定正式项目许可证。在维护者明确许可前，公开源码不等同于授予开源许可证。依赖项目各自适用其许可证。

Codex RC 是独立项目，并非 OpenAI 官方产品；Codex 的账户、模型及服务使用遵循其原有条款。[Codex 官方项目](https://github.com/openai/codex) · [App Server 文档](https://developers.openai.com/codex/app-server)
