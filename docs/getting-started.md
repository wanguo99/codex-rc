# 快速开始与部署指南

[返回项目首页](../README.md) · [完整配置参考](deployment-reference.md)

本指南适用于首次自托管安装。已有部署应先检查当前版本、配置、授权和数据库备份，再按[运维手册](central-m7-operations.md)升级。示例中的固定地址和账号均须替换为实际授权的环境；不要覆盖已有配置或停止现有 Codex 后台。

## 1. 选择模式并构建

- **Central**：在 Linux 上运行统一 Web 服务，管理授权的 Linux / Windows 原生设备，可为多个用户提供独立工作区。目标设备无需安装 RC 客户端。
- **Local**：与本机 Linux Codex 使用同一系统用户，直接连接共享后台。适合单用户单机，不加载 Central 出站 SSH 能力。

服务端需要 Python 3.11+、Node.js 20.19+ / 22.12+、OpenSSL 和 Git。源码构建后由同一后端托管前端，不需要额外 Node.js Web 服务。

```bash
git clone https://github.com/wanguo99/codex-rc.git
cd codex-rc
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
npm --prefix frontend ci
npm --prefix frontend run build
```

目标机必须运行支持所用 App Server 接口的 Codex CLI；从 [Codex 官方仓库](https://github.com/openai/codex) 获取安装方式。

## 2. 初始化并启动 Central

以非 root 的专用服务账号执行。以下仅用于**新安装**：

```bash
umask 077
export CODEX_RC_CENTRAL_DIR="$HOME/.config/codex-rc/central"
scripts/codex-rc init-central
scripts/codex-rc init-vault
.venv/bin/python scripts/init-dev-config.py --config-dir "$CODEX_RC_CENTRAL_DIR"
cp -n examples/central.toml "$CODEX_RC_CENTRAL_DIR/central.toml"
```

初始化会提示设置 Web 管理员和初始密码。凭据库用于保护目标 SSH 密码和专用凭据。默认配置目录须由服务账号所有、权限为 0700。

打开 `$CODEX_RC_CENTRAL_DIR/central.toml`，取消 `mode = "central"` 的注释，其他配置按实际需求启用；模板中相对路径以该配置文件所在目录为基准。

```bash
scripts/codex-rc -c "$CODEX_RC_CENTRAL_DIR/central.toml" --check
scripts/codex-rc -c "$CODEX_RC_CENTRAL_DIR/central.toml"
```

首次本机登录访问 `https://127.0.0.1:6202`。验证开发证书的真实指纹并在受信任客户端显式信任后，用初始化时设置的账号登录。首次登录必须修改密码；请立即完成，不在不可信网络暴露初始凭据。默认 `admin/admin` 只用于受限制的直接首次设置，不允许通过 FRP 公网入口使用。

## 3. 初始化并启动 Local（可选）

如果只需要访问当前 Linux 系统用户的共享后台，选择 Local 即可，不需要建立 Central 账号。

```bash
umask 077
.venv/bin/python scripts/init-dev-config.py
scripts/codex-rc set-local-account
cp -n examples/local.toml "$HOME/.config/codex-rc/local.toml"
```

打开该 TOML 文件，取消 `mode = "local"` 注释，以实际运行 Codex 的系统用户启动：

```bash
scripts/codex-rc -c "$HOME/.config/codex-rc/local.toml" --check
scripts/codex-rc -c "$HOME/.config/codex-rc/local.toml"
```

访问 `https://127.0.0.1:6201`，核验证书、首次登录改密。Local 默认使用 `${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock`。如使用其他 Socket，按 [Local 配置模板](../examples/local.toml) 指定实际私有 Socket。RC 不以 root 接管其他账号的后台。

## 4. 连接目标设备

以下说明适用于 Central。在 Web 工作台的 **连接管理 → 使用教程** 中也可查看并复制分平台命令。

### Linux 目标

如果已经配置 SSH，可跳过安装。否则，设备管理员按发行版任选一组命令：

```bash
# Ubuntu / Debian
sudo apt update
sudo apt install openssh-server
sudo systemctl enable --now ssh
```

```bash
# Fedora / RHEL 系
sudo dnf install openssh-server
sudo systemctl enable --now sshd
```

以实际运行 Codex 的普通用户检查以下命令：

```bash
codex --version
codex app-server daemon version
# 仅在默认后台未运行时启动
codex app-server daemon start
codex app-server daemon version
```

Linux 默认控制 Socket：

```text
${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock
```

自助登记使用标准主目录 `/home/<用户名>/.codex/app-server-control/app-server-control.sock`。自定义 CODEX_HOME、主目录或路径须由部署者核准真实 Socket；不放宽文件权限。

### Windows 原生目标

以设备管理员身份在 PowerShell 安装并启用 OpenSSH Server（若已安装，可跳过安装步骤）：

```powershell
Get-WindowsCapability -Online -Name OpenSSH.Server*
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd
Set-Service -Name sshd -StartupType Automatic
Get-Service sshd
Get-NetFirewallRule -Name OpenSSH-Server-In-TCP
```

限制防火墙允许的 SSH 来源为 Central 主机或可信 VPN，并确认实际 SSH 端口。以运行 Codex 的实际 Windows 本地账号打开**非管理员 PowerShell**：

```powershell
codex --version
codex app-server daemon version
# 仅在默认后台未运行时启动
codex app-server daemon start
codex app-server daemon version
```

Windows 接入使用固定的官方代理命令及该账号默认控制 Socket，无需手动填路径。若 Codex 实际运行在 WSL，则按 Linux 教程准备 WSL 中的 SSH、共享后台以及 Central 到该环境的可信网络路由。

参考：[Windows OpenSSH 官方安装说明](https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse) · [Windows SSH 密钥配置](https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement)。

### SSH 认证与主机核验

Central 必须能通过 LAN / VPN 访问目标的 SSH 地址。密码认证使用实际系统用户的密码（Windows 不使用 Hello PIN），密钥认证使用受限的专用 Ed25519 密钥；只把公钥授权到目标账户。保持目标机原有安全策略。

由运行环境所有者本机读取主机公钥和指纹，向部署者提供公钥而非私钥：

```bash
# Linux
cat /etc/ssh/ssh_host_ed25519_key.pub
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

```powershell
# Windows
Get-Content "$env:ProgramData\ssh\ssh_host_ed25519_key.pub"
ssh-keygen -lf "$env:ProgramData\ssh\ssh_host_ed25519_key.pub"
```

部署者通过独立可信渠道核验后，在 Central 私有配置中维护精确数字 IP、SSH 端口和 Ed25519 主机公钥。known_hosts 每行采用 OpenSSH 格式，非 22 端口使用 `[IP]:port`。禁止未经核验的扫描结果、通配符和任意目标连接。按需加入 TOML：

```toml
mode = "central"
# 以下文件必须由部署者准备并设置私有权限
# ssh_known_hosts = "./ssh-known-hosts"
# windows_ssh_known_hosts = "./windows-ssh-known-hosts"
```

加载已核验的新配置后，在 **连接管理 → 运行环境 → 添加运行环境** 中执行：

1. 选择 Linux 或 Windows 原生（仅在部署已启用时显示）。
2. 填写实际数字 IP、SSH 端口和运行 Codex 的系统用户。
3. 选择密码或专用 Ed25519 私钥认证，按需要选择「记住 SSH 密码（加密保存）」。
4. 点击「验证并连接」；如果要求确认 Web 身份，使用 RC Web 账号密码。未启用 Linux 自助登记的场景先提交申请并联系部署者核准。
5. 已连接后点击「查看会话」。已加载会话自动接入，未加载的历史仅在用户明确恢复时启用。此前已验证且保存可用凭据的环境支持登录后自动连接。

主机授权、非常规 Socket 以及本机绑定的完整规则见[部署与运维参考](deployment-reference.md)。不要为了连接成功而关闭主机验证或使用其他用户的凭据。

## 5. 日常使用 Codex

在实际目标系统用户的终端显式连接共享后台。以下分别为新会话和恢复已有会话的命令：

```bash
codex --remote 'unix://'
codex resume --remote 'unix://' SESSION_ID
```

`SESSION_ID` 替换为原会话 ID，可在网页会话菜单复制。独立后台中的运行中会话不能自动迁入；等该会话工作结束后再按共享后台方式恢复。关闭浏览器或断开 RC 不会中止原生 Codex。控制接口不会自动批准权限或重放写操作。

## 6. 局域网、HTTPS 与长期运行

默认监听回环，不开放远程 HTTP。需要 LAN 访问时，在所选模式 TOML 中配置具体的私有 IPv4 地址，设置匹配域名或 IP SAN 的可信 TLS 证书、私有密钥及精确 Origin：

```toml
# 示例 IP，替换为实际可信 LAN 地址
# lan_host = "192.168.1.10"
# origins = ["https://127.0.0.1:6202", "https://192.168.1.10:6202"]
# tls_cert = "./tls.crt"
# tls_key = "./tls.key"
```

例中的端口为 Central 默认值；Local 改为 6201。真实部署应使用客户端认可的可信证书。通过 VPN 或经授权的 HTTPS FRP TCP 映射访问；FRP 自身传输加密不能替代浏览器端的 HTTPS。

对于 systemd 用户服务，先按模式完成私有配置，确认端口无冲突，使用已提交源码执行隔离构建或安装预览：

```bash
scripts/codex-rc install --mode central --dry-run
scripts/codex-rc install --mode central --build-only
```

正式安装、启动、升级、备份、回退以及自定义启动配置见[运维手册](central-m7-operations.md)及[部署参考](deployment-reference.md)。按实际运行账号和配置执行；不要并行启动占用相同端口或状态库的实例。

## 常见问题

| 现象 | 核对事项 |
| --- | --- |
| 无法连接 | Central 至目标的网络可达性、实际 SSH 端口、SSH 服务和已核验主机公钥 |
| SSH 可登录但 Codex 失败 | 实际系统账号、CLI PATH、共享后台是否正常；Linux 检查 Socket 路径与归属，Windows 检查非交互 CMD 入口 |
| 会话列表为空 | 同一共享后台与 Codex 当前账号，已加载和历史范围、目标授权 |
| 额度不显示 | 共享后台的账户及模型提供方登录状态，而非仅检查独立 CLI 登录 |
| 重连后提示待核对 | 按原操作 ID 和原终端核对结果；不要重复发送或批准 |

进一步参考：[用户功能手册](user-guide.md) · [安全报告](../SECURITY.md)。
