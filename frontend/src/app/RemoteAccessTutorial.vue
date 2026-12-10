<script setup lang="ts">
import TutorialCommand from './TutorialCommand.vue'

defineProps<{ kind: 'frp' | 'tailscale' }>()

const frps = `# frps.toml（公网服务器）
bindPort = 7000
auth.method = "token"
auth.token = "<替换为随机长密钥>"
allowPorts = [{ single = 16202 }]
transport.tls.force = true
transport.tls.certFile = "/path/to/frps.crt"
transport.tls.keyFile = "/path/to/frps.key"`
const frpc = `# frpc.toml（Codex RC 主机）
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
remotePort = 16202`
const frpOrigin = `# central.toml（保留已有配置及其他已授权来源）
origins = ["https://127.0.0.1:6202", "https://localhost:6202", "https://rc.example.com:16202"]
tls_cert = "/path/to/rc-fullchain.crt"
tls_key = "/path/to/rc.key"`
const tailscaleOrigin = `# central.toml（保留其他已授权来源）
origins = ["https://127.0.0.1:6202", "https://localhost:6202", "https://rc-node.example.ts.net"]`
const unit = `# ~/.config/systemd/user/frpc.service
[Unit]
Description=FRP client
After=network-online.target

[Service]
ExecStart=%h/.local/bin/frpc -c %h/.config/frp/frpc.toml
Restart=on-failure
RestartSec=5
UMask=0077

[Install]
WantedBy=default.target`
</script>

<template>
  <template v-if="kind === 'frp'">
    <section class="tutorial-section">
      <h3><span>01</span> 下载与安装 FRP</h3>
      <p>
        适合有公网云服务器、需要通过域名远程访问 Web 工作台的场景。公网服务器运行 frps，Codex RC 所在 Linux
        主机运行 frpc。浏览器访问公网 HTTPS 地址，目标 Codex 设备仍通过 SSH 登记。
      </p>
      <p>
        前往
        <a href="https://github.com/fatedier/frp/releases" target="_blank" rel="noopener noreferrer"
          >FRP 官方下载 ↗</a
        >，两端下载同一版本对应架构的压缩包。x86_64 选择 linux_amd64，aarch64 选择
        linux_arm64；核对官方发布校验信息后解压。
      </p>
      <TutorialCommand
        label="查看架构与解压（替换文件名及目录）"
        command='uname -m&#10;tar -xzf "frp_VERSION_linux_ARCH.tar.gz"&#10;cd "frp_VERSION_linux_ARCH"'
      />
      <TutorialCommand
        label="公网服务器安装 frps"
        command="install -d -m 700 ~/.config/frp&#10;install -d ~/.local/bin&#10;install -m 755 frps ~/.local/bin/frps&#10;~/.local/bin/frps --version"
      />
      <TutorialCommand
        label="Codex RC 主机安装 frpc"
        command="install -d -m 700 ~/.config/frp&#10;install -d ~/.local/bin&#10;install -m 755 frpc ~/.local/bin/frpc&#10;~/.local/bin/frpc --version"
      />
    </section>
    <section class="tutorial-section">
      <h3><span>02</span> 配置公网服务器</h3>
      <p>
        将 frp.example.com 与 rc.example.com 替换为自己的域名，并解析到公网服务器。示例使用控制端口 7000，Web
        转发端口 16202。申请或配置受信任的 FRP TLS 证书（主机名为 frp.example.com），并在客户端配置信任的 CA。
      </p>
      <TutorialCommand label="生成随机 FRP Token" command="openssl rand -hex 32" />
      <TutorialCommand label="frps.toml" :command="frps" />
      <p>
        保存为 ~/.config/frp/frps.toml，替换占位密钥和证书路径。云安全组与防火墙仅允许必要的控制端口和 Web
        转发端口，尽可能限制来源；不要对公网开放管理面板或 SSH。
      </p>
      <TutorialCommand
        label="校验并启动 frps"
        command="chmod 600 ~/.config/frp/frps.toml&#10;~/.local/bin/frps verify -c ~/.config/frp/frps.toml&#10;~/.local/bin/frps -c ~/.config/frp/frps.toml"
      />
    </section>
    <section class="tutorial-section">
      <h3><span>03</span> 配置 Codex RC 主机</h3>
      <p>
        示例转发 RC 默认 HTTPS 端口 6202；如果部署使用其他端口，请同步替换。TCP 转发保留端到端 HTTPS，RC
        证书本身须受到浏览器信任、覆盖外部访问域名及仍需使用的本地地址；FRP 链路 TLS 不能替代 Web HTTPS。
      </p>
      <TutorialCommand label="Codex RC HTTPS 配置片段" :command="frpOrigin" />
      <p>
        合并到现有配置文件，先使用实际配置路径执行 codex-rc -c 配置文件 --check，再按部署方式更新
        RC；不要覆盖账号、数据目录或现有授权。
      </p>
      <TutorialCommand label="frpc.toml" :command="frpc" />
      <p>
        保存为 ~/.config/frp/frpc.toml。两端 Token 必须一致，证书和 CA
        路径按实际文件替换，私钥和配置只允许对应服务用户读取。
      </p>
      <TutorialCommand
        label="校验并启动 frpc"
        command="chmod 600 ~/.config/frp/frpc.toml&#10;~/.local/bin/frpc verify -c ~/.config/frp/frpc.toml&#10;~/.local/bin/frpc -c ~/.config/frp/frpc.toml"
      />
    </section>
    <section class="tutorial-section">
      <h3><span>04</span> 保持运行与访问验证</h3>
      <p>
        前台连接测试通过后，Linux 可选使用 systemd 用户服务（不要与已有 FRP 服务重复启动）。以下为 frpc
        示例，frps 所在主机将程序名和配置名相应替换为 frps。
      </p>
      <TutorialCommand label="systemd 用户服务" :command="unit" />
      <TutorialCommand
        label="启用与检查用户服务"
        command="systemctl --user daemon-reload&#10;systemctl --user enable --now frpc.service&#10;systemctl --user status frpc.service"
      />
      <p>
        先结束已验证的前台进程再启用对应服务。如需注销后持续运行并开机启动，由管理员按系统策略为服务用户配置
        linger。
      </p>
      <TutorialCommand
        label="外部 HTTPS 验证"
        command="curl --fail https://rc.example.com:16202/api/v2/health/ready"
      />
      <p>
        用手机或电脑访问 https://rc.example.com:16202，使用自己的 Web 账号登录。如果失败，依次核对 frps/frpc
        日志、端口、安全组、证书与 RC 的精确 Origin 配置。
      </p>
      <p class="tutorial-note">
        不要关闭证书验证、公开 Token 或配置通配 Origin。FRP 只负责到 Web 服务的网络连接，不代替 Codex RC
        登录和目标 SSH 授权。
      </p>
      <div class="tutorial-links">
        <a href="https://gofrp.org/en/docs/setup/" target="_blank" rel="noopener noreferrer">官方安装 ↗</a>
        <a
          href="https://gofrp.org/en/docs/features/common/configure/"
          target="_blank"
          rel="noopener noreferrer"
          >配置与校验 ↗</a
        >
        <a
          href="https://gofrp.org/en/docs/features/common/network/network-tls/"
          target="_blank"
          rel="noopener noreferrer"
          >TLS 配置 ↗</a
        >
      </div>
    </section>
  </template>
  <template v-else>
    <section class="tutorial-section">
      <h3><span>01</span> 下载与安装 Tailscale</h3>
      <p>
        适合个人或团队的私有网络访问，无需公网服务器或公网 FRP 映射。Codex RC
        主机及访问网页的电脑、手机加入同一个获授权的 tailnet。
      </p>
      <p>
        从
        <a href="https://tailscale.com/download" target="_blank" rel="noopener noreferrer"
          >Tailscale 官方下载 ↗</a
        >
        安装对应的 Linux、Windows、macOS、iOS 或 Android 客户端。Linux
        也可按以下方式下载安装脚本，先查看脚本再执行。
      </p>
      <TutorialCommand
        label="Linux 安装"
        command="curl -fsSL https://tailscale.com/install.sh -o tailscale-install.sh&#10;# 核对脚本内容后执行&#10;sh tailscale-install.sh"
      />
      <TutorialCommand
        label="登录并查看网络状态"
        command="sudo tailscale up&#10;tailscale status&#10;tailscale ip -4"
      />
      <p>
        按照登录链接完成授权，手机或电脑使用自己的 Tailscale 账号加入获授权的同一
        tailnet。已有连接时先检查状态，无需重复初始化。
      </p>
    </section>
    <section class="tutorial-section">
      <h3><span>02</span> 配置私有 HTTPS 访问</h3>
      <p>
        在 Tailscale 管理后台启用 MagicDNS 与 HTTPS 证书。使用 Tailscale Serve 将私有 HTTPS 入口代理到 RC
        的本地 HTTPS 服务（默认 6202）。保持 RC 监听回环即可，不需要指定 Tailscale 的 100.x 地址为 LAN 监听。
      </p>
      <p>
        本地 RC TLS 证书须匹配 127.0.0.1 并被 Tailscale
        所在主机信任。默认自签名证书不能直接视为可信；管理员需配置受信任的证书或本地
        CA。先确保以下验证成功，不关闭证书校验。
      </p>
      <TutorialCommand
        label="Debian / Ubuntu 安装已核验的本地 CA（可选）"
        command="sudo install -m 644 /path/to/rc-ca.crt /usr/local/share/ca-certificates/codex-rc-ca.crt&#10;sudo update-ca-certificates"
      />
      <p>
        在 RC 配置中指定该 CA 签发的服务端证书及私钥，按部署方式更新。先确保以下验证成功，不关闭证书校验。
      </p>
      <TutorialCommand
        label="验证本地 HTTPS"
        command="curl --fail https://127.0.0.1:6202/api/v2/health/ready"
      />
      <TutorialCommand
        label="启动私有 HTTPS 代理"
        command="sudo tailscale serve --bg https://127.0.0.1:6202&#10;tailscale serve status"
      />
      <p>
        Serve 状态会显示实际 HTTPS 地址。将该地址加入 RC 配置的精确 Origin
        列表（下方仅为示例），保留已有合法来源，先校验配置再按部署方式更新 RC。
      </p>
      <TutorialCommand label="Codex RC HTTPS 配置片段" :command="tailscaleOrigin" />
      <p class="tutorial-note">
        Tailscale HTTPS 证书域名可能出现在公开证书透明度日志中，但 Serve 仅在授权 tailnet 内访问。不要开启公开
        Funnel；通过 tailnet 访问策略仅授权需要使用 RC 的用户或设备访问 HTTPS 443。
      </p>
    </section>
    <section class="tutorial-section">
      <h3><span>03</span> 连接设备与访问验证</h3>
      <p>
        若 Central 无法通过局域网访问某个 Codex 目标，也可让该目标加入 tailnet，在目标查看 Tailscale IPv4
        地址，再按 Linux / Windows 教程登记 SSH 连接。保留 SSH 登录认证、已核验的 Ed25519 主机公钥及对应 OS
        用户授权；访问策略仅允许 Central 连接目标的实际 SSH 端口。
      </p>
      <TutorialCommand
        label="检查网络及外部 HTTPS（替换域名）"
        command="tailscale status&#10;tailscale serve status&#10;curl --fail https://rc-node.example.ts.net/api/v2/health/ready"
      />
      <p>
        在已授权的手机或电脑浏览器访问 Serve 显示的 HTTPS 地址，登录 Codex
        RC。若连接失败，检查设备在线状态、tailnet 授权、Serve 状态、后端 TLS 和 RC Origin。仅访问 Web
        工作台不需要在每个 Codex 设备安装 Tailscale。
      </p>
      <div class="tutorial-links">
        <a href="https://tailscale.com/docs/install/linux" target="_blank" rel="noopener noreferrer"
          >Linux 安装 ↗</a
        >
        <a
          href="https://tailscale.com/docs/reference/tailscale-cli/serve"
          target="_blank"
          rel="noopener noreferrer"
          >Serve 配置 ↗</a
        >
        <a
          href="https://tailscale.com/docs/how-to/set-up-https-certificates"
          target="_blank"
          rel="noopener noreferrer"
          >HTTPS 证书 ↗</a
        >
        <a href="https://tailscale.com/docs/features/access-control" target="_blank" rel="noopener noreferrer"
          >访问控制 ↗</a
        >
      </div>
    </section>
  </template>
</template>
