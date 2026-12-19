# Codex RC · Linux x86_64 使用说明

Codex RC 让你在手机和电脑浏览器中查看、继续和管理多台设备上的 Codex 会话。只需在一台 Linux x86_64 主机上运行本包。网页和 Python 运行时已内置，无需安装 Node.js 或 Python。

每台目标设备（包括本机）都需要可登录的 SSH 服务和可用的 Codex CLI。先在目标账号的终端确认 Codex 能正常工作。Web 管理员与 SSH 用户分别认证。

## 1. 校验与安装

如果已经解压，进入含本文件的目录，从下方第二个代码块开始。首次下载时，把压缩包和同一版本的 SHA256SUMS 放在同一目录，执行以下命令。任何校验失败都应停止安装。

```bash
sha256sum -c SHA256SUMS
mkdir codex-rc-linux
tar -xzf codex-rc-linux-amd64.tar.gz -C codex-rc-linux
cd codex-rc-linux
```

校验包内文件，查看版本和构建信息。README.md 也在校验范围内。

```bash
sha256sum -c SHA256SUMS
./codex-rc --package-info
```

## 2. 首次启动

用普通用户操作。以下命令适用于全新安装，已有实例请先看第 6 节。

```bash
umask 077
cp -n codex-rc.toml.example codex-rc.toml
chmod 600 codex-rc.toml
./codex-rc -c codex-rc.toml
```

保持终端打开。在运行服务的电脑上访问 https://127.0.0.1:6202 ，核对浏览器证书的 SHA-256 指纹与终端输出一致。用 admin 和终端仅显示一次的初始密码登录，按提示修改密码。不要分享启动截图、私钥或数据目录。

无桌面的服务器可在自己的电脑上执行 `ssh -N -L 6202:127.0.0.1:6202 user@server`，将 user@server 换成服务器登录地址，保持隧道打开，再访问上面的地址。

## 3. 配置端口、手机访问与 SSH

按 Ctrl+C 停止前台 RC。编辑 codex-rc.toml，取消所需字段前的 # 并修改值，不要重复定义。以下各项按需启用。

```toml
port = 6202
# 手机与服务器在同一可信局域网时，填运行 RC 的主机实际内网地址
# lan_host = "192.168.1.10"

# 个人部署可允许所有 Web 用户首次确认指定远程 Linux 主机（SSH 端口 22）
# ssh_direct_only = true
# ssh_first_use_networks = ["192.168.1.20/32"]
```

- 手机访问示例为 https://192.168.1.10:6202 。证书的 SAN 需包含实际地址，防火墙只向可信网络开放。公网转发须使用可信 HTTPS 证书，在 origins 中加入实际 HTTPS 来源，并支持 WebSocket。
- 默认数据目录为 `~/.config/codex-rc/central`，权限应为 0700。保持 config_dir 不变才能继续使用原账号和连接。相对路径按配置文件所在目录解析。
- 默认关闭网段首次确认。也可通过 ssh_known_hosts 指定已核验的 Ed25519 主机公钥文件。Windows 原生目标使用 windows_ssh_known_hosts。本机与服务同账号接入需要额外授权，见模板末尾的绑定说明。

首次初始化后，检查配置并重新启动。

```bash
./codex-rc -c codex-rc.toml --check
./codex-rc -c codex-rc.toml
```

## 4. 开始使用

1. 在「连接管理」点「＋」，选择目标系统，填写 SSH 地址、端口、用户名和认证信息。Linux 默认 Socket 路径按目标用户生成，使用自定义目录时请核对。
2. 点击「验证并连接」。首次确认时，在目标 Linux 主机执行 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`，核对指纹一致后再点「信任并连接」。指纹不符时停止连接。
3. 在「活跃会话」打开已加载的会话，或从「全部会话」选择历史会话并按提示恢复。新建会话时选择连接和工作目录，创建后发送第一条消息。
4. 在网页查看输出、回答问题或逐项审批。关闭网页不会主动停止原生任务。终端与网页需连接同一账号的共享 Codex 后台才能同步。

## 5. 可选的 systemd 用户服务

完成首次登录后先按 Ctrl+C 停止前台实例。以下示例使用默认数据目录，仅供首次安装。已有同名文件请先备份。若配置使用相对路径，移动前改成绝对路径。

```bash
install -d ~/.local/bin ~/.config/systemd/user
install -m 755 codex-rc ~/.local/bin/codex-rc
install -m 600 codex-rc.toml ~/.config/codex-rc/central/central.toml
install -m 644 codex-rc.service ~/.config/systemd/user/codex-rc.service
systemctl --user daemon-reload
systemctl --user enable --now codex-rc.service
systemctl --user status codex-rc.service
```

修改安装后的 central.toml 后执行 `systemctl --user restart codex-rc.service`。查看日志用 `journalctl --user -u codex-rc.service -n 50`。日志可能含敏感信息，请勿直接公开。

## 6. 升级与排错

- **升级**。在新目录解压并校验新版。停止旧 RC（前台按 Ctrl+C，用户服务执行 `systemctl --user stop codex-rc.service`），私下备份旧程序、配置和完整数据目录。仅替换程序，沿用原启动参数。按第 5 节安装的用户执行 `install -m 755 codex-rc ~/.local/bin/codex-rc`，再执行 `systemctl --user start codex-rc.service`。若数据库已升级，回退前须核对兼容性，保留升级后的数据副本。
- **提示 Another Codex RC instance**。已有进程占用数据目录。用 `pgrep -a -x codex-rc` 和第 5 节的状态命令检查旧实例，不要删除数据目录或重启 Codex Daemon。
- **网页打不开**。检查端口及监听地址。默认仅本机可访问。在服务主机执行 `curl -ksS --noproxy '*' https://127.0.0.1:6202/api/v2/health/ready`，预期 status 为 ready。按实际端口调整，-k 仅用于本机无凭据诊断。
- **SSH 成功但无会话**。核对目标用户、Socket 路径和权限，在目标账号下执行 `codex app-server daemon version` 检查共享后台。

[完整安装指南](https://github.com/wanguo99/codex-rc/blob/main/docs/getting-started.md) · [配置参考](https://github.com/wanguo99/codex-rc/blob/main/docs/deployment-reference.md) · [远程访问](https://github.com/wanguo99/codex-rc/blob/main/docs/remote-access-guide.md)
