# FRP 与 Tailscale 远程访问指南

[文档索引](index.md) · [快速开始](getting-started.md)

工作台侧栏「使用教程」内提供 Linux、Windows、FRP、Tailscale 四个教程。Linux/Windows 用于配置 Codex 目标的 SSH 连接；后两项用于实现不同网络间的 Web 访问，均为可选方案，不改变目标的 SSH 授权。教程中的命令与配置仅供阅读和复制，不会自动执行。

| 方案 | 适用场景 | 安装位置 |
| --- | --- | --- |
| FRP | 有公网服务器和域名，需访问公开 HTTPS 入口 | 公网服务器 frps、Codex RC 主机 frpc |
| Tailscale | 个人或团队通过私有网络访问，不需要开放公网入口 | Codex RC 主机、访问网页的电脑与手机 |

以下使用默认 RC 端口 6202；替换实际端口、域名、路径及证书，并保留现有授权、数据目录与合法 Origin。工作台入口为 `/`，登录页为 `/login`。配置反向代理时请保留完整的站点根路径、`/api/v2/` 和 WebSocket 连接。旧书签 `/central/` 仍可打开。

## FRP

1. 从 [FRP 官方 Releases](https://github.com/fatedier/frp/releases) 选择相同版本、对应 CPU 架构的 Linux 包（x86_64 对应 amd64、aarch64 对应 arm64），核对发布校验信息后解压。
2. 在公网服务器安装 frps，在 RC 主机安装 frpc。示例在解压目录执行：

   ```bash
   install -d -m 700 ~/.config/frp
   install -d ~/.local/bin
   # 公网服务器
   install -m 755 frps ~/.local/bin/frps
   # RC 主机（在另一台机器执行）
   install -m 755 frpc ~/.local/bin/frpc
   ```

3. 配置公网服务器的域名解析、证书及私有 Token（可用 `openssl rand -hex 32` 生成），将以下片段保存为 `~/.config/frp/frps.toml`：

   ```toml
   bindPort = 7000
   auth.method = "token"
   auth.token = "<替换为随机长密钥>"
   allowPorts = [{ single = 16202 }]
   transport.tls.force = true
   transport.tls.certFile = "/path/to/frps.crt"
   transport.tls.keyFile = "/path/to/frps.key"
   ```

4. 在 RC 主机保存 `~/.config/frp/frpc.toml`：

   ```toml
   serverAddr = "frp.example.com"
   serverPort = 7000
   auth.method = "token"
   auth.token = "<与服务端一致的密钥>"
   transport.tls.enable = true
   transport.tls.trustedCaFile = "/path/to/frps-ca.crt"
   transport.tls.serverName = "frp.example.com"

   [[proxies]]
   name = "codex-rc"
   type = "tcp"
   localIP = "127.0.0.1"
   localPort = 6202
   remotePort = 16202
   ```

   保护 Token、私钥与配置文件权限。安全组仅允许所需端口（控制端口 7000、转发端口 16202），尽可能限制来源；不公开管理面板或 SSH。

5. RC 使用浏览器信任、匹配访问域名及所需本地地址的 HTTPS 证书（不同于 frps 的链路证书）。合并以下配置，不覆盖其他项：

   ```toml
   origins = ["https://127.0.0.1:6202", "https://localhost:6202", "https://rc.example.com:16202"]
   tls_cert = "/path/to/rc-fullchain.crt"
   tls_key = "/path/to/rc.key"
   ```

   使用实际配置文件执行 `codex-rc -c 配置文件 --check`，再按部署方式更新 RC。不要关闭 TLS 验证。

6. 两端分别校验并启动对应程序：

   ```bash
   # 公网服务器
   chmod 600 ~/.config/frp/frps.toml
   ~/.local/bin/frps verify -c ~/.config/frp/frps.toml
   ~/.local/bin/frps -c ~/.config/frp/frps.toml
   # RC 主机
   chmod 600 ~/.config/frp/frpc.toml
   ~/.local/bin/frpc verify -c ~/.config/frp/frpc.toml
   ~/.local/bin/frpc -c ~/.config/frp/frpc.toml
   ```

   前台验证成功后可按 Web 教程中的 systemd 用户服务模板配置持续运行，避免同时启动重复进程。

7. 在访问端检查 `curl --fail https://rc.example.com:16202/api/v2/health/ready`，再打开实际 HTTPS 地址登录。失败时检查日志、证书、端口及 Origin。

官方参考：[下载安装](https://gofrp.org/en/docs/setup/) · [配置校验](https://gofrp.org/en/docs/features/common/configure/) · [TCP](https://gofrp.org/en/docs/features/tcp-udp/) · [TLS](https://gofrp.org/en/docs/features/common/network/network-tls/)。

## Tailscale

1. 从 [官方下载](https://tailscale.com/download) 为主机、电脑、手机安装对应客户端。Linux 可下载安装脚本，检查其内容后运行：

   ```bash
   curl -fsSL https://tailscale.com/install.sh -o tailscale-install.sh
   # 核对脚本后运行
   sh tailscale-install.sh
   sudo tailscale up
   tailscale status
   tailscale ip -4
   ```

   登录链接完成授权，访问端加入同一获授权的 tailnet。已有连接只需确认状态。

2. 在管理后台启用 MagicDNS 和 HTTPS 证书。使用 Serve 将 tailnet 内 HTTPS 代理到回环 RC。RC 本地 TLS 证书需覆盖 127.0.0.1，并由主机系统信任；默认自签名证书需要独立建立信任。可配置可信本地 CA 签发的服务端证书，指定 RC 的 tls_cert/tls_key，并按部署方式更新 RC。Debian / Ubuntu 上可使用以下命令安装已核验的 CA 公共证书（替换实际路径，不复制私钥）：

   ```bash
   sudo install -m 644 /path/to/rc-ca.crt /usr/local/share/ca-certificates/codex-rc-ca.crt
   sudo update-ca-certificates
   ```

   验证本地 HTTPS 后再启用 Serve：

   ```bash
   curl --fail https://127.0.0.1:6202/api/v2/health/ready
   sudo tailscale serve --bg https://127.0.0.1:6202
   tailscale serve status
   ```

   无需将 Tailscale 的 100.x 地址设为 RC 的 LAN 监听。HTTPS 证书域名可能进入公开证书透明度日志。不要开启 Funnel。

3. 根据 Serve 显示的实际 HTTPS 地址，把精确 Origin 合并至现有 RC 配置，校验后按部署方式更新：

   ```toml
   origins = ["https://127.0.0.1:6202", "https://localhost:6202", "https://rc-node.example.ts.net"]
   ```

4. 通过 tailnet 访问控制仅授权所需用户/设备访问 RC HTTPS 443。手机和电脑访问实际 Serve 地址，并登录自己的 Web 账号。如果目标 SSH 设备也需要跨网络访问，可在目标加入 tailnet，核对其数字 IP 和 Ed25519 SSH 主机公钥，按 Linux/Windows 教程登记；仅授权 Codex RC 主机访问该目标的实际 SSH 端口。

5. 使用 `tailscale status`、RC 主机的 `tailscale serve status` 和访问端的 `curl --fail https://rc-node.example.ts.net/api/v2/health/ready` 核对链路；检查后端证书、访问策略和 Origin，不绕过证书校验。

官方参考：[Linux 安装](https://tailscale.com/docs/install/linux) · [Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) · [HTTPS](https://tailscale.com/docs/how-to/set-up-https-certificates) · [访问控制](https://tailscale.com/docs/features/access-control)。

以上为基于官方文档的配置示例，不代表实际 FRP/Tailscale 部署已经验收。
