<script setup lang="ts">
import { ref } from 'vue'
import WorkspaceTabs from '../../shared/ui/WorkspaceTabs.vue'
import TutorialCommand from './TutorialCommand.vue'
import RemoteAccessTutorial from './RemoteAccessTutorial.vue'

const platforms = [
  { id: 'linux', label: 'Linux 平台' },
  { id: 'windows', label: 'Windows 平台' },
  { id: 'frp', label: 'FRP' },
  { id: 'tailscale', label: 'Tailscale' },
] as const
const platform = ref<(typeof platforms)[number]['id']>('linux')
const linuxSocket = '${CODEX_HOME:-$HOME/.codex}/app-server-control/app-server-control.sock'
const windowsHostKey = '$env:ProgramData\\ssh\\ssh_host_ed25519_key.pub'
const windowsAuthorizedKeys = '%USERPROFILE%\\.ssh\\authorized_keys'
const windowsAdminKeys = '%ProgramData%\\ssh\\administrators_authorized_keys'
const setupCodex = 'codex --version\ncodex app-server daemon version'
const startCodex = 'codex app-server daemon start\ncodex app-server daemon version'
</script>

<template>
  <div class="connection-tutorial">
    <p class="tutorial-intro">
      Codex RC 通过 SSH 连接本机或远程设备上目标账号的 Codex 共享后台。目标设备无需安装 RC 客户端或
      FRPC。Linux / Windows 教程用于登记 SSH 设备。FRP / Tailscale 教程用于配置跨网络的 Web
      访问。请按实际需求选择，仅操作你获授权的设备。
    </p>
    <WorkspaceTabs
      class="tutorial-tabs"
      label="教程平台"
      :tabs="platforms"
      :active="platform"
      controls="connection-tutorial-platform"
      @select="platform = $event"
    />
    <div
      id="connection-tutorial-platform"
      class="tutorial-content"
      role="tabpanel"
      :aria-labelledby="'connection-tutorial-platform-tab-' + platform"
    >
      <template v-if="platform === 'linux' || platform === 'windows'">
        <section class="tutorial-section">
          <h3><span>01</span> 安装与启动 SSH</h3>
          <template v-if="platform === 'linux'">
            <p>
              在目标 Linux 设备上安装 OpenSSH Server；已有 SSH
              服务的设备无需重复安装。安装和启用服务通常需要系统管理员权限。
            </p>
            <TutorialCommand
              label="Ubuntu / Debian"
              command="sudo apt update&#10;sudo apt install openssh-server&#10;sudo systemctl enable --now ssh&#10;systemctl status ssh"
            />
            <TutorialCommand
              label="Fedora / RHEL 系"
              command="sudo dnf install openssh-server&#10;sudo systemctl enable --now sshd&#10;systemctl status sshd"
            />
            <p>服务正常运行后，确认实际 SSH 端口（默认 22）。</p>
          </template>
          <template v-else>
            <p>
              在目标 Windows 10/11 或 Windows Server 中，以管理员身份打开 PowerShell。已有 OpenSSH Server
              的设备只需检查服务状态。
            </p>
            <TutorialCommand
              label="管理员 PowerShell"
              command="Get-WindowsCapability -Online -Name OpenSSH.Server*&#10;# 未安装时执行下一行&#10;Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0&#10;Start-Service sshd&#10;Set-Service -Name sshd -StartupType Automatic&#10;Get-Service sshd"
            />
            <TutorialCommand
              label="检查 Windows 防火墙"
              command="Get-NetFirewallRule -Name OpenSSH-Server-In-TCP"
            />
            <p>
              确认服务状态为 Running。请管理员只允许运行 Codex RC 的主机或受信任的 VPN 网络访问 SSH。无需安装
              WSL。
            </p>
          </template>
          <TutorialCommand
            v-if="platform === 'linux'"
            label="查看设备 IP 和登录用户"
            command="hostname -I&#10;whoami"
          />
          <TutorialCommand v-else label="查看设备 IP 和登录用户" command="ipconfig&#10;whoami" />
          <p>
            选择运行 Codex RC 的主机能访问的设备 IP。Windows 的
            <code>whoami</code> 若显示计算机名与用户名，登记时填写本地用户名部分。
          </p>
          <p class="tutorial-note">
            确认运行 Codex RC 的主机能通过局域网或 VPN 访问设备。不要仅为了接入而关闭防火墙、开放公网 SSH
            或允许 root 登录。
          </p>
        </section>

        <section class="tutorial-section">
          <h3><span>02</span> 配置 SSH 身份验证</h3>
          <p>
            <strong>密码认证：</strong>设备允许 SSH 密码认证时，输入运行 Codex 的系统账号密码。Web
            登录密码仅用于登录 Codex RC。{{
              platform === 'windows'
                ? 'Windows 本地账号使用账户密码而非 Windows Hello PIN。'
                : '无需以 root 身份登录。'
            }}
          </p>
          <p>
            <strong>密钥认证：</strong>推荐使用专门为这台设备生成的 Ed25519
            密钥，不复用其他重要账号的私钥。在受信任的管理终端生成密钥：
          </p>
          <TutorialCommand label="生成专用 SSH 密钥" command="ssh-keygen -t ed25519 -f codex-rc-device" />
          <template v-if="platform === 'linux'">
            <p>
              将生成的 <code>codex-rc-device.pub</code> 公钥追加到目标用户的
              <code>~/.ssh/authorized_keys</code>（不要覆盖已有公钥）。也可通过已授权的 SSH 登录使用：
            </p>
            <TutorialCommand
              label="授权公钥（示例）"
              command="ssh-copy-id -i codex-rc-device.pub -p 22 coder@192.0.2.10"
            />
            <p>
              目标用户的 <code>~/.ssh</code> 和 <code>authorized_keys</code> 应由该用户拥有，并分别使用 700 和
              600 权限。
            </p>
          </template>
          <template v-else>
            <p>
              普通用户将公钥追加到 <code>{{ windowsAuthorizedKeys }}</code>；默认 Windows OpenSSH
              管理员组账户使用 <code>{{ windowsAdminKeys }}</code>，并需符合系统 ACL 要求。不要放宽文件权限。
            </p>
            <a
              href="https://learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement"
              target="_blank"
              rel="noopener noreferrer"
              >微软 Windows SSH 密钥配置文档 ↗</a
            >
          </template>
          <p>在运行 Codex RC 的主机上验证 SSH 连接。请替换示例用户名、地址和端口。</p>
          <TutorialCommand label="SSH 连接检查" command="ssh -p 22 coder@192.0.2.10" />
          <TutorialCommand
            label="专用密钥连接检查（私钥所在终端）"
            command="ssh -i codex-rc-device -p 22 coder@192.0.2.10"
          />
          <p class="muted small">
            先核对主机指纹。公钥是 .pub
            文件，连接认证所用的是专用私钥及其解密口令（如有）；不要把私钥或密码写入公开 Issue 或日志。
          </p>
        </section>

        <section class="tutorial-section">
          <h3><span>03</span> 配置 Codex 共享后台</h3>
          <p>
            使用目标机上运行 Codex 的同一系统用户，确保 Codex CLI 已安装，且非交互 SSH 环境也能找到
            codex。未安装时可依官方指引安装；已安装则直接检查版本。
          </p>
          <a href="https://github.com/openai/codex" target="_blank" rel="noopener noreferrer"
            >Codex CLI 官方安装说明 ↗</a
          >
          <TutorialCommand
            label="安装示例（已有 npm）"
            :command="
              platform === 'windows' ? 'npm.cmd install -g @openai/codex' : 'npm install -g @openai/codex'
            "
          />
          <p>
            {{
              platform === 'windows'
                ? '用实际 Codex 账户打开非管理员 PowerShell。'
                : '以实际 Codex 用户打开普通终端（不要使用 sudo 启动 Codex）。'
            }}
            首先检查默认共享后台；若已经可用，不需要重启。
          </p>
          <TutorialCommand label="查询 CLI 和后台版本" :command="setupCodex" />
          <p>
            连接时，Codex RC 确认标准控制 Socket 缺失后可通过 SSH 尝试一次启动。也可以在目标设备上手动启动：
          </p>
          <TutorialCommand label="启动共享后台" :command="startCodex" />
          <template v-if="platform === 'linux'">
            <p>
              Linux 使用 Unix Socket，默认位置为
              <code>{{ linuxSocket }}</code>。请保持用户归属和私有权限不变：
            </p>
            <TutorialCommand
              label="检查控制 Socket"
              :command="
                'test -S &quot;' + linuxSocket + '&quot; &amp;&amp; ls -l &quot;' + linuxSocket + '&quot;'
              "
            />
            <p>
              默认自助登记使用
              <code>/home/用户名/.codex/app-server-control/app-server-control.sock</code>。自定义 CODEX_HOME
              或非标准主目录应请部署者核准实际 Socket。
            </p>
          </template>
          <template v-else>
            <p>
              Windows 原生接入使用该账户的默认后台，无需填写 Socket 路径。可在运行 Codex RC
              的主机上执行以下只读检查，确认非交互 SSH 环境正常。
            </p>
            <TutorialCommand
              label="Windows SSH 后台检查"
              command="ssh -T -p 22 coder@192.0.2.10 'cmd.exe /d /c codex --version'&#10;ssh -T -p 22 coder@192.0.2.10 'cmd.exe /d /c codex app-server daemon version'"
            />
          </template>
          <p>后续在目标设备终端使用共享后台进行新会话或恢复历史，网页可连接同一后台：</p>
          <TutorialCommand label="共享后台新会话" command="codex --remote 'unix://'" />
          <TutorialCommand
            label="共享后台恢复会话（替换 ID）"
            command="codex resume --remote 'unix://' SESSION_ID"
          />
          <p class="tutorial-note">
            已有独立后台中的运行中会话不会自动迁移。请先在原终端完成工作，之后再从共享后台恢复；不要强制接管或停止原会话。
          </p>
        </section>

        <section class="tutorial-section">
          <h3><span>04</span> 登记并连接设备</h3>
          <p>
            新设备须在授权范围内确认指纹或由部署者预先核验 SSH 主机公钥，以下命令仅用于读取目标设备的 Ed25519
            主机公钥和指纹：
          </p>
          <TutorialCommand
            v-if="platform === 'linux'"
            label="Linux 主机公钥"
            command="cat /etc/ssh/ssh_host_ed25519_key.pub&#10;ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub"
          />
          <TutorialCommand
            v-else
            label="Windows 主机公钥"
            :command="
              'Get-Content &quot;' +
              windowsHostKey +
              '&quot;\nssh-keygen -lf &quot;' +
              windowsHostKey +
              '&quot;'
            "
          />
          <p>
            部署者将已核验的公钥登记到 Codex RC 的
            <code>{{ platform === 'linux' ? 'ssh_known_hosts' : 'windows_ssh_known_hosts' }}</code>
            可信主机配置。没有授权时请联系部署者，不要跳过主机身份校验。
          </p>
          <ol>
            <li>切换本页面上方的「连接」，点击「添加 Codex 设备」。本机与远端均使用 SSH 登记。</li>
            <li>
              输入目标设备的数字 IP、SSH 端口（默认 22）和运行 Codex 的 SSH
              用户名。自助连接会自动识别系统，无法识别时在指纹弹窗中选择 Linux 或 Windows 原生。
            </li>
            <li>
              选择密码或专用 Ed25519 私钥认证。需要自动重连时，在提供该选项的部署中可勾选「记住 SSH
              密码（加密保存）」。
            </li>
            <li>
              点击「验证并连接」。自助添加时无需再次输入 Web 密码。首次连接如提示主机指纹，请核对后再信任。{{
                platform === 'linux'
                  ? '未开启自助登记时，提交登记并等待部署者核准，再进行连接。'
                  : '若地址未获授权，请联系部署者开启该设备的首次确认或预设 Windows 公钥。'
              }}
            </li>
            <li>
              显示「已连接」后，点击「查看会话」。已加载的会话自动接入；历史会话需要明确恢复。连接验证成功并保存凭据后，可在登录时自动重连。
            </li>
          </ol>
          <p class="tutorial-note">
            同一控制后台不能重复登记给其他 Web 用户。请使用真实设备和自己的授权账号；连接名默认自动生成。
          </p>
        </section>

        <section class="tutorial-section">
          <h3>常见问题</h3>
          <dl>
            <dt>SSH 连接失败或超时</dt>
            <dd>检查地址、端口、SSH 服务、防火墙和账户认证策略，确认运行 Codex RC 的主机能访问目标设备。</dd>
            <dt>SSH 已认证，但 Codex 连接失败</dt>
            <dd>
              检查 Codex CLI 的 PATH、同账号共享后台是否已运行{{
                platform === 'linux' ? '、Socket 路径和权限' : '、CMD 下能否执行 Codex 命令'
              }}；保持现有后台不变，先进行只读检查。
            </dd>
            <dt>连接后没有会话或额度</dt>
            <dd>
              确认使用同一 Codex 系统用户和共享后台，并在该设备上完成需要的 Codex
              账户登录。独立运行中的会话不等于共享后台会话。
            </dd>
            <dt>WSL 环境如何连接？</dt>
            <dd>
              若 Codex 运行在 WSL，按 Linux 教程配置该发行版的 SSH 和共享后台，并确认运行 Codex RC
              的主机能访问它。
            </dd>
          </dl>
          <div class="tutorial-links">
            <a
              href="https://github.com/wanguo99/codex-rc#统一工作台"
              target="_blank"
              rel="noopener noreferrer"
              >Codex RC 项目文档 ↗</a
            >
            <a
              :href="
                platform === 'linux'
                  ? 'https://documentation.ubuntu.com/server/how-to/security/openssh-server/'
                  : 'https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse'
              "
              target="_blank"
              rel="noopener noreferrer"
              >OpenSSH 官方安装文档 ↗</a
            >
          </div>
        </section>
      </template>
      <RemoteAccessTutorial v-else-if="platform === 'frp' || platform === 'tailscale'" :kind="platform" />
    </div>
  </div>
</template>

<style scoped>
.connection-tutorial {
  min-width: 0;
  display: grid;
  gap: 12px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.tutorial-intro {
  color: var(--muted);
}
.tutorial-tabs {
  min-width: 0;
  padding-inline: 0;
}
.tutorial-content {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.tutorial-content :deep(.tutorial-section) {
  display: grid;
  gap: 10px;
  padding: 14px;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel);
}
.tutorial-content :deep(.tutorial-section h3) {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
}
.tutorial-content :deep(.tutorial-section h3 span) {
  padding: 1px 7px;
  border-radius: 5px;
  color: var(--accent);
  background: var(--accent-bg);
  font-size: 12px;
}
.tutorial-content :deep(.tutorial-section ol) {
  padding-left: 1.5em;
  margin: 0;
}
.tutorial-content :deep(.tutorial-section li + li),
.tutorial-content :deep(.tutorial-section dt:not(:first-child)) {
  margin-top: 7px;
}
.tutorial-content :deep(.tutorial-section dl) {
  margin: 0;
}
.tutorial-content :deep(.tutorial-section dt) {
  font-weight: 650;
}
.tutorial-content :deep(.tutorial-section dd) {
  margin: 2px 0 0;
  color: var(--muted);
}
.tutorial-content :deep(.tutorial-section a) {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.tutorial-content :deep(.tutorial-note) {
  padding: 9px 11px;
  border-left: 3px solid var(--accent);
  border-radius: 4px;
  background: var(--surface-soft);
  color: var(--muted);
}
.tutorial-content :deep(.tutorial-links) {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
}
@media (max-width: 520px) {
  .tutorial-content :deep(.tutorial-section) {
    padding: 10px;
  }
}
</style>
