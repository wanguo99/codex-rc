# Windows 桌面控制台

> **历史候选说明**（2026-12-26 核对）。Windows 服务端构建已停用。请按[快速开始](getting-started.md)部署 Linux 单文件。需要管理 Windows 上的 Codex 会话时，请看 [Windows 原生目标](getting-started.md#windows-原生目标)。

以下内容保留旧版 Windows x64 候选的操作和验收记录。当时的每用户安装程序为 `codex-rc-setup-x64.exe`，安装后可从开始菜单打开 **Codex RC**。见 [Windows 桌面候选工作流](https://github.com/wanguo99/codex-rc/blob/91c824d/.github/workflows/windows-desktop.yml)。

## 配置和启停

1. 在 **状态目录** 中填入新目录的绝对路径，或选择已有 Codex RC 状态目录。全新安装默认使用用户目录下的 `codex-rc-data`。如要接续此前通过 `--data-dir` 启动的实例，先正常停止原进程，再选用它原来的目录。应用通过 Windows 权限校验后继续使用同一数据库、账号和证书。
2. 设置 **HTTPS 端口**，默认 `6202`。可以决定是否允许普通账号自助注册，该选项默认关闭。
3. 点击 **启动** 保存设置并启动服务。界面显示监听地址、证书指纹和启动错误。启动成功后点击 **打开网页**。首次初始化仅在控制台显示一次 `admin` 的临时密码，登录后按页面要求修改。
4. 点击 **停止** 等待连接和服务正常退出，再修改端口或配置。最小化窗口时服务继续运行。关闭窗口时可确认停止服务并退出。

桌面控制台以当前 Windows 普通用户身份运行。HTTPS 只监听本机回环地址。会话和设备仍由 Web 工作台管理。安装和卸载只管理程序与快捷方式，用户状态目录独立保存。Windows SCM 安装和开机托管仍是跨平台方案的独立工作项。

如果状态目录的上级权限被拒，可改选用户目录下的新的私有目录。用于既有账号时，选择原目录或使用[备份与恢复流程](deployment-reference.md)迁移。原生命令行候选仍可执行离线维护操作。

## 构建验收

2026-12-09，候选 `bde8c02628` 通过 Windows Server 2025 普通账户的 Central 首启、端口冲突、配置生效、复用状态及正常停止，并通过安装、打开控制台窗口和卸载检查。Linux 后端回归共收录 287 项，其中 9 项跳过，前端类型检查与构建通过。Windows 11 实机的安装及完整 GUI 操作仍待验收。 [Windows 验收](https://github.com/wanguo99/codex-rc/actions/runs/48201717698)
