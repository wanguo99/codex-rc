# 快速开始与部署指南

[返回项目首页](../README.md) · [完整配置参考](deployment-reference.md)

本指南适用于首次自托管安装。已有部署应先检查当前版本、配置、授权和数据库备份，再按[运维手册](central-m7-operations.md)升级。示例中的固定地址和账号均须替换为实际授权的环境；不要覆盖已有配置或停止现有 Codex 后台。

## 单文件候选

### Linux x86_64（推荐）

公开归档及校验清单见 [GitHub Releases](https://github.com/wanguo99/codex-rc/releases)。开发候选也可从 [Linux release 工作流](https://github.com/wanguo99/codex-rc/actions/workflows/linux-release.yml) 成功运行的构建中下载 `codex-rc-linux-amd64` 制品。工作流在 Ubuntu 22.04 打包，在 Ubuntu 24.04 复验，验证从指定前序版本升级和回退、配置启动及归档校验。前序版本按[当次构建配置](release-checklist.md)核对。手动运行生成候选，经授权的版本标签触发公开发行。

Actions 候选 ZIP 解压后包含 `codex-rc-linux-amd64.tar.gz` 和外层 `SHA256SUMS`。先校验外层，再在新目录内解包并校验内部文件：

```bash
sha256sum -c SHA256SUMS
mkdir codex-rc-linux
tar -xzf codex-rc-linux-amd64.tar.gz -C codex-rc-linux
cd codex-rc-linux
sha256sum -c SHA256SUMS
./codex-rc --package-info
```

| 归档文件 | 用途 |
| --- | --- |
| `codex-rc` | 单个 ELF 可执行文件，包含 Python、后端、前端和固定 SQLite 运行库；无需另装 Python 或 Node.js |
| `README.md` | [离线安装、配置、使用与升级说明](../examples/linux/README.md)，早期版本未附带 |
| `codex-rc.toml.example` | 注释完整的配置模板 |
| `codex-rc.service` | systemd 用户服务模板 |
| `SHA256SUMS` | 内部所有交付文件的校验值 |
| `evidence.json` | 构建平台、源码提交、前端及程序摘要、运行库和包大小 |

普通用户在交互终端首次启动（不需要 sudo）：

```bash
cp codex-rc.toml.example codex-rc.toml
chmod 600 codex-rc.toml
./codex-rc -c codex-rc.toml
```

首次在空的默认目录启动单文件时，程序会在 `~/.config/codex-rc/central` 初始化 `central.sqlite3`、密钥、证书和管理员账号。控制台只显示一次随机初始密码，同时输出证书指纹。核对指纹后访问 `https://127.0.0.1:6202/login`，用 `admin` 登录并更改密码。首次启动无需单独运行源码初始化命令。

默认仅监听回环 HTTPS 6202。若要使用其他状态目录，请在首次启动前设置 `config_dir` 或传入 `--data-dir`。使用可信 LAN 或公网证书时按[配置参考](deployment-reference.md#toml-启动配置)填写。程序运行时会将依赖解包到可写且允许执行的临时目录，持久数据保存在状态目录。目标设备仍需要兼容的 Codex CLI 与 SSH 服务。

#### systemd 用户服务

新安装先在交互终端完成首次初始化与登录改密，随后 Ctrl+C 退出。以下命令适用于默认状态目录，已有文件不应直接覆盖；非默认安装位置须同时调整单元中的 `ExecStart`。

```bash
install -d -m 700 ~/.config/codex-rc/central
install -d ~/.local/bin ~/.config/systemd/user
install -m 755 codex-rc ~/.local/bin/codex-rc
install -m 600 codex-rc.toml ~/.config/codex-rc/central/central.toml
install -m 644 codex-rc.service ~/.config/systemd/user/codex-rc.service
~/.local/bin/codex-rc -c ~/.config/codex-rc/central/central.toml --check
systemctl --user daemon-reload
systemctl --user enable --now codex-rc.service
systemctl --user status codex-rc.service
```

若要在 Linux 用户未登录时也启动，可由有权管理员配置该用户的 systemd linger。首次运行不可直接交给 systemd（初始密码必须在交互终端显示）。若配置中的相对路径随文件搬移而变化，先改为准确的路径再校验。

#### 单文件升级与回退

**先核对数据库版本。** 在原程序支持时，用 `codex-rc doctor -c <配置文件>` 核对实际数据库版本，用新版 `--package-info` 中的 `schemaVersion` 查看目标版本。当前完整服务使用 schema 25。旧库为 21 至 24 时，请按[离线副本升级流程](central-m7-operations.md#offline-schema-23)验证备份、演练升级、核对撤权记录与未确认操作，再切换到独立副本并重新登录。其他版本先核对适用的恢复流程。以下原地替换步骤仅适用于相同 schema。

保留状态目录和真实 TOML，先验证私有备份，确保没有 RC 在途写入，核对新版 `--package-info` 中声明的旧构建。保留上一可执行文件，在独立位置验证新文件和相同配置的 `--check`；在安排好的维护窗口只停止 RC 用户服务，替换程序并启动，验证 HTTPS 就绪、登录、WSS 及旧标签页。失败时按[运维手册](central-m7-operations.md)回退程序和适用的数据库检查点，不能盲目对新库启动旧程序。验证全部成功后清理旧可执行文件，仅保留当前程序及独立的数据库备份；不要保留多套开发构建目录。操作不停止 SSH 或目标 Codex 后台。现有维护部署使用统一发布入口完成源码构建与固定二进制切换；迁移需要明确授权，不自动转移其他部署。

### Windows 候选（历史跨平台）

已停用 Windows 服务端构建。旧版 `codex-rc-portable-candidate` 的测试范围和限制见 [P5 跨平台候选记录](os-platform-abstraction-plan.md#77-p5-单文件候选与旧标签页)。当前 Linux 服务仍可[连接 Windows 目标](#windows-原生目标)。

## 1. 构建

以下源码流程供 Linux 开发与验证使用。正式部署使用上面的 Linux 单文件。Codex RC 可由普通用户运行，无需 sudo。所有目标（含本机）都通过已核验的 SSH 接入。旧版的本机直连配置会被拒绝，旧数据不会自动迁入。

### 构建 Linux 单文件

普通 Linux x86_64 开发账号需要 Docker、Python 3.11+、Git、Bash、curl 和 GNU coreutils。首次准备依赖需联网。先从[工具版本记录](tools/devtool.md)独立核对摘要，再执行仓库中的程序。

```bash
git clone https://github.com/wanguo99/codex-rc.git
cd codex-rc
sha256sum -c devtool.sha256
./devtool config set -b config-origin-backend-origin-frontend
./devtool build
```

开发单文件位于 `output/config-origin-backend-origin-frontend/target/backend/codex-rc`，前端已经嵌入。运行时无需 Docker 或额外的 Node.js Web 服务。包含升级资源的包和验证方法见[构建指南](build-framework.md#生成候选和更新)。

### 可选的源码调试环境

仅在需要按下一节直接运行源码时，在开发检出中额外准备 Python 3.11+、Node.js 20.19+ / 22.12+、OpenSSL 和 Git。源码服务使用仓库内的 `frontend/dist`，与 Devtool 管理的单文件输出隔离。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
npm --prefix frontend ci
npm --prefix frontend run build
```

目标机必须运行支持所用 App Server 接口的 Codex CLI；从 [Codex 官方仓库](https://github.com/openai/codex) 获取安装方式。

## 2. 从源码初始化并启动 Codex RC

以非 root 的专用服务账号执行。以下命令仅适用于**全新开发环境**，会在同一个私有目录下创建开发用 TLS 证书、配置、管理员账号及凭据库。

```bash
umask 077
export CODEX_RC_CENTRAL_DIR="$HOME/.config/codex-rc/central"
.venv/bin/python scripts/init-dev-config.py --config-dir "$CODEX_RC_CENTRAL_DIR"
cp -n examples/central.toml "$CODEX_RC_CENTRAL_DIR/central.toml"
scripts/codex-rc init-admin -c "$CODEX_RC_CENTRAL_DIR/central.toml" --data-dir "$CODEX_RC_CENTRAL_DIR"
scripts/codex-rc init-vault
```

`init-admin` 提示设置 Web 管理员和初始密码。`-c` 指定 TOML，`--data-dir` 指定状态目录。显式指定目录时，如果 `CODEX_RC_CENTRAL_DIR` 或配置中的 `config_dir` 另有设置，应当指向同一目录。`init-vault` 使用上面导出的目录，生成保护 SSH 凭据的密钥。私有目录须由服务账号所有，权限为 `0700`。

打开 `$CODEX_RC_CENTRAL_DIR/central.toml`，按需启用配置项。模板中相对路径以配置文件所在目录为准。新配置无需设置运行模式。已有配置的[兼容规则](deployment-reference.md#toml-启动配置)不改变现有数据位置。

```bash
scripts/codex-rc -c "$CODEX_RC_CENTRAL_DIR/central.toml" --check
scripts/codex-rc -c "$CODEX_RC_CENTRAL_DIR/central.toml"
```

首次本机登录访问 `https://127.0.0.1:6202`。验证开发证书的真实指纹并在受信任客户端显式信任后，用初始化时设置的账号登录。首次登录必须修改密码；请立即完成，不在不可信网络暴露初始凭据。默认 `admin/admin` 只用于受限制的直接首次设置，不允许通过 FRP 公网入口使用。

### 记住账号与填充密码

登录页为 `/login`，登录成功后进入工作台 `/`。启用公开注册时，从登录页点击「注册账号」或访问 `/?register=1`。旧书签 `/central/` 仍可打开。点击密码框右侧的眼睛可查看或隐藏密码。下次使用相同站点登录时，点击用户名或密码框，从浏览器或系统密码管理器选择账号，确认填充后点击登录。保存、切换和删除凭据均由密码管理器处理，是否显示建议取决于浏览器设置和站点安全环境。

在个人设备上勾选「保持登录」后，登录凭据按服务端配置保留，默认 30 天，期限从登录时起算。未勾选时使用会话 Cookie，最长 8 小时。记住账号和保持登录可分别选择。同一站点、同一浏览器配置内的新标签页共享有效登录。网络中断后，联网刷新即可重新核验登录。退出、撤销、到期或清除网站数据后需要重新登录。

## 3. 本机 SSH 接入

本机和远程 Linux 采用同一 SSH 接入方式：启用目标机 OpenSSH Server，核验主机公钥，以实际运行 Codex 的 Linux 用户认证，使用固定目标控制 Socket。可以登记已核验的回环 SSH 地址；同服务 Linux 账号需要部署者额外配置 [显式同账号 SSH 授权](central-local-target.md)。不再提供直接打开本机 Unix Socket 的选项。

## 4. 连接目标设备

也可在 Web 工作台的 **侧栏 → 使用教程** 中查看并复制分平台命令。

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

对已明确授权的标准 Linux 目标，连接时优先尝试现有控制 Socket。如果 SSH 已认证且确认默认 Socket 不存在（包括重启后原生临时 Socket 别名失效），RC 通过同一 SSH 连接以目标普通用户执行一次官方 `codex app-server daemon start`，再重新打开原绑定 Socket。正常后台不执行任何启动命令；异常权限、自定义路径或不能确认缺失时仍须手动检查。启动失败时不反复尝试，不执行安装、升级、重启或停止命令。Windows 流程见下节。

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

限制防火墙允许的 SSH 来源为 运行 Codex RC 的主机或可信 VPN，并确认实际 SSH 端口。以运行 Codex 的实际 Windows 本地账号打开**非管理员 PowerShell**：

```powershell
codex --version
codex app-server daemon version
# 仅在默认后台未运行时启动
codex app-server daemon start
codex app-server daemon version
```

Windows 接入使用固定的官方代理命令及该账号默认控制 Socket，无需手动填路径。代理连接失败时，RC 检查同一 Windows 账号的 CLI 和后台状态。确认标准用户目录的默认 Socket 缺失且授权仍有效时，RC 通过同一 SSH 连接运行一次 `cmd.exe /d /c codex app-server daemon start`，然后重新连接代理并验证目录。自动启动要求普通权限的 SSH 会话允许启动脱离终端的子进程。自定义 CODEX_HOME、残留 Socket 或路径权限不明时，可在目标机用上述命令核对。 [官方后台生命周期说明](https://github.com/openai/codex/blob/rust-v0.175.0/codex-rs/app-server-daemon/README.md)。若 Codex 实际运行在 WSL，则按 Linux 教程准备 WSL 中的 SSH、共享后台，并确认运行 Codex RC 的主机能通过可信网络访问该环境。

参考：[Windows OpenSSH 官方安装说明](https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse) · [Windows SSH 密钥配置](https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement)。

### SSH 认证与主机核验

运行 Codex RC 的主机必须能通过 LAN 或 VPN 访问目标的 SSH 地址。Web 密码用于登录工作台。SSH 密码认证使用实际系统账号的密码（Windows 不使用 Hello PIN），密钥认证使用受限的专用 Ed25519 密钥；只把公钥授权到目标账户。保持目标机原有安全策略。

由连接所有者在目标设备上读取主机公钥和指纹，向部署者提供公钥而非私钥：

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

部署者通过独立可信渠道核验后，在 Codex RC 私有配置中维护精确数字 IP、SSH 端口和 Ed25519 主机公钥。known_hosts 每行采用 OpenSSH 格式，非 22 端口使用 `[IP]:port`。禁止未经核验的扫描结果、通配符和任意目标连接。按需在 TOML 中指定可信主机文件。

```toml
# 以下文件必须由部署者准备并设置私有权限
# ssh_known_hosts = "./ssh-known-hosts"
# windows_ssh_known_hosts = "./windows-ssh-known-hosts"
```

加载已核验的新配置后，在 **连接管理 → 添加 Codex 设备** 中登记目标。

1. 选择 Linux 或 Windows 原生（仅在部署已启用时显示）。
2. 填写实际数字 IP、SSH 端口和运行 Codex 的系统用户。
3. 选择密码或专用 Ed25519 私钥认证，按需要选择「记住 SSH 密码（加密保存）」。
4. 点击「验证并连接」。有效登录期间无需再次输入 RC Web 密码。未启用 Linux 自助登记的场景先提交申请并联系部署者核准。
5. 已连接后点击「查看会话」。已加载会话自动接入，未加载的历史仅在用户明确恢复时启用。此前已验证且保存可用凭据的环境支持登录后自动连接。

主机授权、非常规 Socket 以及本机 SSH 授权的完整规则见[部署与运维参考](deployment-reference.md)。不要为了连接成功而关闭主机验证或使用其他用户的凭据。

## 5. 日常使用 Codex

在实际目标系统用户的终端显式连接共享后台。以下分别为新会话和恢复已有会话的命令：

```bash
codex --remote 'unix://'
codex resume --remote 'unix://' SESSION_ID
```

`SESSION_ID` 替换为原会话 ID，可在网页会话菜单复制。独立后台中的运行中会话不能自动迁入；等该会话工作结束后再按共享后台方式恢复。关闭浏览器或断开 RC 不会中止原生 Codex。控制接口不会自动批准权限或重放写操作。

## 6. 局域网、HTTPS 与长期运行

默认监听回环，不开放远程 HTTP。需要 LAN 访问时，在 TOML 中配置具体的私有 IPv4 地址，设置匹配域名或 IP SAN 的可信 TLS 证书、私有密钥和精确的 Origin。

```toml
# 示例 IP，替换为实际可信 LAN 地址
# lan_host = "192.168.1.10"
# origins = ["https://127.0.0.1:6202", "https://192.168.1.10:6202"]
# tls_cert = "./tls.crt"
# tls_key = "./tls.key"
```

示例使用默认端口 6202。真实部署应使用客户端认可的可信证书。通过 VPN 或经授权的 HTTPS FRP TCP 映射访问；FRP 自身传输加密不能替代浏览器端的 HTTPS。详见侧栏「使用教程」及 [FRP 与 Tailscale 下载、安装与配置](remote-access-guide.md)。

对于 systemd 用户服务，先完成私有配置、首次交互初始化与端口核对，使用[单文件安装模板](#单文件候选)。从源码部署也须经 Linux 候选构建生成可执行文件，不再提供 Python 源码安装、静态热发布或旧版本目录式回退。已有维护部署按[统一发布入口](shared-release.md)处理。

## 常见问题

| 现象 | 核对事项 |
| --- | --- |
| 无法连接 | 运行 Codex RC 的主机到目标设备的网络可达性、实际 SSH 端口、SSH 服务和已核验主机公钥 |
| SSH 可登录但 Codex 失败 | 实际系统账号、CLI PATH、共享后台是否正常；Linux 检查 Socket 路径与归属，Windows 检查非交互 CMD 入口 |
| 会话列表为空 | 同一共享后台与 Codex 当前账号，已加载和历史范围、目标授权 |
| 额度不显示 | 共享后台的账户及模型提供方登录状态，而非仅检查独立 CLI 登录 |
| 重连后提示待核对 | 按原操作 ID 和原终端核对结果；不要重复发送或批准 |

进一步参考：[用户功能手册](user-guide.md) · [安全报告](../SECURITY.md)。
